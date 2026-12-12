"""Opt-in observation inside the existing official backtest invocation.

No orders, signals, prices or engine results are changed. Raw shifted entry
signals precede the engine's position/cash filters. Equity is sampled BEFORE
each candle is executed, at that candle's open, not its later close/high/low.
The final point includes the SDK's explicit force exits. This is simulated
execution, not a venue fill or proof of complete real-world execution costs.
The initial contract covers linear isolated, single-entry/full-exit positions;
partial/adjusted open positions produce UNKNOWN rather than invented equity.
"""
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
from decimal import Decimal
from functools import partial
import hashlib
import gzip
import json
import math
from pathlib import Path
import zlib

UNKNOWN = "UNKNOWN"
MAX_BYTES = 256 * 1024 * 1024
# Physical storage stays bounded; compressed minute streams may expand farther.
MAX_LOGICAL_BYTES = 2 * 1024 * 1024 * 1024
_FT11_BACKTESTING_SHA256 = "ee2ae2c3511224518f81a286abb1bd2d4c3428e851b75c7564615808869c4b6e"


def observation_engine(binding):
    observer = binding.get('backtest_observation', {})
    engine = observer.get('engine', '2026.10') if isinstance(observer, dict) else None
    if engine not in ('2026.10', '2026.11'):
        raise ValueError('observation_sdk_not_verified')
    return engine


def observation_name(binding):
    setting = binding.get('backtest_observation', {})
    if type(setting) is not dict or 'codec' in setting and setting['codec'] != 'gzip':
        raise ValueError('observation_codec')
    return 'observations.jsonl.gz' if 'codec' in setting else 'observations.jsonl'


class _StoredWriter:
    def __init__(self, stream):
        self.stream = stream

    def write(self, raw):
        if self.stream.tell()+len(raw) > MAX_BYTES:
            raise ValueError('observation_artifact_bound')
        return self.stream.write(raw)

    def flush(self):
        self.stream.flush()


@contextmanager
def _observation_writer(path, binding):
    compressed = observation_name(binding).endswith('.gz')
    with Path(path).open('xb') as raw:
        if compressed:
            with gzip.GzipFile(fileobj=_StoredWriter(raw), mode='wb', filename='', mtime=0) as stream:
                yield stream
        else:
            yield raw


class _GzipLines:
    """One gzip member, bounded inflation and readline buffers; no full-file copy."""
    def __init__(self, source):
        self.source, self.decoder = source, zlib.decompressobj(31)
        self.pending = self.buffer = b''
        self.total, self.done = 0, False

    def readline(self, limit):
        while b'\n' not in self.buffer and len(self.buffer) < limit and not self.done:
            chunk = self.pending or self.source.read(65536)
            if not chunk:
                raise ValueError('observation_gzip_incomplete')
            try:
                piece = self.decoder.decompress(chunk, min(65536, limit-len(self.buffer)))
            except zlib.error:
                raise ValueError('observation_gzip_invalid') from None
            self.pending = self.decoder.unconsumed_tail
            self.total += len(piece)
            if self.total > MAX_LOGICAL_BYTES:
                raise ValueError('observation_logical_bound')
            self.buffer += piece
            if self.decoder.eof:
                if self.decoder.unused_data or self.source.read(1):
                    raise ValueError('observation_gzip_tail')
                self.done = True
        stop = self.buffer.find(b'\n')+1
        stop = min(stop or len(self.buffer), limit)
        result, self.buffer = self.buffer[:stop], self.buffer[stop:]
        return result


@contextmanager
def open_observation(path, binding, source=None):
    with (Path(path).open('rb') if source is None else nullcontext(source)) as stream:
        yield _GzipLines(stream) if observation_name(binding).endswith('.gz') else stream


def _number(value):
    if isinstance(value, bool) or not math.isfinite(float(value)):
        raise ValueError("observation_nonfinite_number")
    return str(Decimal(str(value)))


def _at(value):
    if value.tzinfo is None:
        raise ValueError("observation_timezone_required")
    return value.astimezone(timezone.utc).isoformat()


def _terminal_open_only(processed, start, end, binding):
    """An exact comparison cutoff is an open-only valuation row, not a future bar.

    Reject before the SDK can process its stop/limit range. Input preparation
    must retain the real source separately and bind this explicit sentinel;
    this observer never edits the data or the engine's order behavior.
    Legacy invocations without the opt-in comparison grid remain unchanged.
    """
    grid = binding.get('backtest_valuation_grid')
    if grid is None:
        return
    if (type(grid) is not dict or set(grid) != {'start','end','step_seconds'}
            or [datetime.fromisoformat(grid[k].replace('Z','+00:00')) for k in ('start','end')]
                != [start,end]):
        raise ValueError('observation_effective_window_mismatch')
    for frame in processed.values():
        terminal = frame.loc[frame['date'] == end]
        if len(terminal) != 1:
            raise ValueError('observation_terminal_open_required')
        row = terminal.iloc[0]
        price = float(row['open'])
        if (not math.isfinite(price) or price <= 0
                or any(float(row[k]) != price for k in ('high','low','close'))
                or float(row['volume']) != 0):
            raise ValueError('observation_terminal_future_bar')


@contextmanager
def observe_backtests(path, binding):
    """Patch only this finite backtesting process; always restore SDK methods.

    Writes a new streaming artifact in the original stage-private directory.
    An interrupted run has no END record and cannot be consumed as complete.
    """
    import freqtrade
    import freqtrade.optimize.backtesting as B
    from freqtrade.persistence import LocalTrade
    from sys import _getframe
    engine = observation_engine(binding)
    if freqtrade.__version__ != engine:
        raise ValueError("observation_sdk_not_verified")
    if engine == '2026.11':
        if hashlib.sha256(Path(B.__file__).read_bytes()).hexdigest() != _FT11_BACKTESTING_SHA256:
            raise ValueError('observation_sdk_not_verified')
        observer = binding['backtest_observation']
        # This opt-in backtest must emit from the exact independently frozen source.
        source = Path(__file__).resolve()
        source_bytes = source.read_bytes()
        if (observer.get('path') != str(source) or observer.get('bytes') != len(source_bytes)
                or observer.get('sha256') != hashlib.sha256(source_bytes).hexdigest()):
            raise ValueError('observation_sdk_source_mismatch')
    names = ("backtest", "_get_ohlcv_as_lists", "time_pair_generator", "backtest_loop",
             "_enter_trade", "_collate_rejected", "check_order_cancel", "check_order_replace",
             "cancel_open_orders", "handle_left_open", "_time_pair_generator_det", "check_for_trade_entry")
    originals = {name: getattr(B.Backtesting, name) for name in names}
    pair_lock_descriptor = vars(B.PairLocks)["is_pair_locked"]
    is_pair_locked = B.PairLocks.is_pair_locked
    loop_code = originals["backtest_loop"].__code__
    path = Path(path)
    digest = hashlib.sha256()
    size = count = 0
    active = entry_context = None
    logical_limit = MAX_LOGICAL_BYTES if observation_name(binding).endswith('.gz') else MAX_BYTES
    with _observation_writer(path, binding) as stream:
        def emit(record, *, terminal=False):
            nonlocal size, count
            raw = (json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False)+"\n").encode()
            if len(raw) > 1024 * 1024 or size+len(raw) > logical_limit:
                raise ValueError("observation_artifact_bound")
            stream.write(raw)
            size += len(raw)
            if not terminal:
                digest.update(raw)
                count += 1

        def opportunity_point(at):
            evidence = {}
            if active["entry_evaluations"]:
                evidence["entry_evaluations"] = active["entry_evaluations"]
                active["entry_evaluations"] = []
            if active.get("pool_at") == at:
                membership = active["pool_membership"]
                if membership != active.get("published_membership"):
                    active["published_membership"] = membership
                    active["pool_revision"] += 1
                    evidence["entry_pool_members"] = list(membership[0])
                    evidence["managed_outside_entry_pool"] = list(membership[1])
                evidence["entry_pool_revision"] = active["pool_revision"]
            return evidence

        def snapshot(engine, at, phase, balance=None, *, entry_terminations=()):
            closed = Decimal(_number(LocalTrade.bt_total_profit))
            equity = active["capital"] + closed
            positions, gaps = [], []
            for trade in LocalTrade.bt_trades_open:
                if not trade.has_open_position:
                    continue
                rows = active["data"].get(trade.pair, [])
                cursor = active["cursors"].get(trade.pair, 0)
                while cursor < len(rows) and rows[cursor][B.DATE_IDX] < at:
                    cursor += 1
                active["cursors"][trade.pair] = cursor
                rate = rows[cursor][B.OPEN_IDX] if cursor < len(rows) and rows[cursor][B.DATE_IDX] == at else None
                position = dict(trade_id=trade.id, pair=trade.pair, quantity=_number(trade.amount),
                    mark=UNKNOWN if rate is None else _number(rate),
                    funding_usdt=UNKNOWN if trade.funding_fees is None else _number(trade.funding_fees))
                if trade.funding_fees is None:
                    gaps.append('NATIVE_FUNDING_STATE_MISSING')
                elif trade.nr_of_successful_entries != 1 or trade.nr_of_successful_exits:
                    gaps.append("PARTIAL_OR_ADJUSTED_OPEN_POSITION")
                elif rate is None:
                    gaps.append("COMMON_TIME_OPEN_PRICE_MISSING")
                else:
                    # Native profit_abs excludes prior realized partial exits and includes
                    # entry fees, accrued funding AND a hypothetical closing fee. Only the
                    # latter is added back: no exit fee has actually occurred at this point.
                    profit = Decimal(_number(trade.calculate_profit(float(rate)).profit_abs))
                    exit_fee = Decimal(_number(rate))*Decimal(_number(trade.amount))*Decimal(_number(trade.fee_close))
                    position.update(native_profit_abs=str(profit), uncharged_exit_fee=str(exit_fee))
                    equity += profit + exit_fee
                positions.append(position)
            if balance is not None:
                if positions:
                    gaps.append("FINAL_OPEN_POSITION")
                elif Decimal(_number(balance)) != equity:
                    # Native summation/rounding can differ slightly; retain both originals.
                    if abs(Decimal(_number(balance))-equity) > Decimal("0.0000001"):
                        gaps.append("FINAL_BALANCE_DISAGREEMENT")
                equity = Decimal(_number(balance))
            emit(dict(kind="POINT", at=_at(at), phase=phase, equity_usdt=UNKNOWN if gaps else str(equity),
                closed_profit_usdt=str(closed), positions=positions, gaps=sorted(set(gaps)), **opportunity_point(at),
                **({"entry_order_terminations": entry_terminations} if entry_terminations else {})))

        def backtest(engine, processed, start_date, end_date):
            nonlocal active
            if active is not None:
                raise ValueError("observation_one_backtest_per_invocation")
            _terminal_open_only(processed, start_date, end_date, binding)
            cfg = engine.strategy.config
            capital = cfg.get("dry_run_wallet")
            if (cfg.get("trading_mode") != "futures" or cfg.get("margin_mode") != "isolated"
                    or type(capital) not in (int, float) or capital <= 0
                    or cfg.get("dry_run") is not True):
                raise ValueError("observation_linear_isolated_test_required")
            active = dict(capital=Decimal(_number(capital)), data={}, cursors={},
                          end_date=end_date, entry_terminations=[], entry_evaluations=[], pool_revision=0)
            emit(dict(kind="HEADER", schema_version=1, engine=freqtrade.__version__, binding=binding,
                start=_at(start_date), end=_at(end_date), step_seconds=int(engine.timeframe_td.total_seconds()),
                capital_basis="ALL_COMMITTED_ACCOUNT_CAPITAL", initial_capital_usdt=_number(capital),
                price_basis="CANDLE_OPEN_BEFORE_BAR_EXECUTION", execution="SIMULATED_OFFICIAL_BACKTEST"))
            emit(dict(kind="POINT", at=_at(start_date), phase="INITIAL", equity_usdt=_number(capital),
                closed_profit_usdt="0", positions=[], gaps=[]))
            result = originals["backtest"](engine, processed, start_date, end_date)
            snapshot(engine, end_date, "FINAL", result["final_balance"],
                     entry_terminations=active["entry_terminations"])
            for trade in LocalTrade.bt_trades:
                # The normal ZIP uses minified orders. Retain native filled/canceled
                # timestamps, quantities and order funding fields without inventing
                # fill assumptions from candle touches or reinterpreting them as LIVE.
                emit(dict(kind='NATIVE_TRADE_FINAL', trade_id=trade.id, pair=trade.pair,
                    is_short=trade.is_short, fee_open=_number(trade.fee_open),
                    fee_close=_number(trade.fee_close),
                    funding_usdt=UNKNOWN if trade.funding_fees is None else _number(trade.funding_fees),
                    orders=[order.to_json(trade.entry_side,minified=False) for order in trade.orders]))
            emit(dict(kind="END", records=count, sha256=digest.hexdigest(),
                final_balance=_number(result["final_balance"])), terminal=True)
            stream.flush()
            return result

        def ohlcv(engine, processed):
            data = originals["_get_ohlcv_as_lists"](engine, processed)
            active["data"] = data
            for pair, rows in data.items():
                emit(dict(kind="COVERAGE", pair=pair, rows=len(rows)))
                for row in rows:
                    flags = [int(row[k] == 1) for k in (B.LONG_IDX, B.ELONG_IDX, B.SHORT_IDX, B.ESHORT_IDX)]
                    if any(flags):
                        emit(dict(kind="SIGNAL", pair=pair, at=_at(row[B.DATE_IDX]), flags=flags,
                            basis='SHIFTED_PREVIOUS_CLOSED_CANDLE'))
            return data

        def detail_ticks(engine, current_time, pairs):
            # The SDK has already refreshed the pair list here. Open trades can
            # also be visited outside that list. Record both observed inputs.
            if active is None:
                yield from originals["_time_pair_generator_det"](engine, current_time, pairs)
                return
            frame = {}
            pool = tuple(pairs)
            outside = tuple(sorted({trade.pair for trade in LocalTrade.bt_trades_open}.difference(pool)))
            active.update(pool_at=current_time, pool_membership=(pool, outside))
            for tick in originals["_time_pair_generator_det"](engine, current_time, pairs):
                at, is_first, _, _, pair = tick
                active["evaluation_tick"] = (engine, current_time, pair) if is_first else None
                active["frame_origins"] = frame
                try:
                    yield tick
                finally:
                    active["evaluation_tick"] = None

        def evaluate_entry(engine, row):
            direction = originals["check_for_trade_entry"](engine, row)
            tick = active.get("evaluation_tick") if active is not None else None
            if (tick is not None and tick[0] is engine
                    and _getframe(1).f_code is originals["time_pair_generator"].__code__
                    and (row[B.LONG_IDX] == 1 or row[B.SHORT_IDX] == 1)):
                _, frame_at, pair = tick
                origin = dict(pair=pair, parent_at=_at(row[B.DATE_IDX]), frame_at=_at(frame_at),
                              direction=direction)
                active["frame_origins"][pair] = origin
                active["entry_evaluations"].append(origin)
            return direction

        def generator(engine, *args, **kwargs):
            previous = None
            for value in originals["time_pair_generator"](engine, *args, **kwargs):
                at = value[0]
                if at != previous:
                    snapshot(engine, at, "BEFORE_BAR")
                    previous = at
                active["loop_tick"] = (engine, at, value[1], value[2],
                                       active.get("frame_origins", {}).get(value[1]))
                try:
                    yield value
                finally:
                    active["loop_tick"] = None

        def entry_events(engine, pair, row):
            if (entry_context is not None and entry_context[0] is engine
                    and entry_context[1] == pair and entry_context[2] is row):
                return entry_context[4]
            return None

        def enter_trade(engine, pair, row, direction, *args, **kwargs):
            trade = originals["_enter_trade"](engine, pair, row, direction, *args, **kwargs)
            events = entry_events(engine, pair, row)
            existing = args[1] if len(args) > 1 else kwargs.get("trade")
            if events is not None and direction == entry_context[3] and existing is None:
                events.append(dict(branch="ENTRY_CALL_RETURNED", trade_id=None if trade is None else trade.id))
            return trade

        def collate_rejected(engine, pair, row):
            result = originals["_collate_rejected"](engine, pair, row)
            events = entry_events(engine, pair, row)
            if events is not None:
                events.append(dict(branch="NO_TRADE_SLOT"))
            return result

        def observe_pair_lock(pair, now=None, side="*"):
            blocked = is_pair_locked(pair, now, side)
            if entry_context is not None:
                caller = _getframe(1)
                engine, expected_pair, row, direction, _, checks = entry_context
                # Only the native entry condition calls from this frame. A
                # strategy or order callback can check the same lock itself.
                if caller.f_code is loop_code and caller.f_locals.get("self") is engine:
                    matches = (pair == expected_pair and now == row[B.DATE_IDX]
                               and side == direction and type(blocked) is bool)
                    checks.append(blocked if matches else None)
            return blocked

        def pending_entry(trade, order, at):
            if active is not None and order.ft_is_open and order.side == trade.entry_side:
                return dict(at=_at(at), pair=trade.pair, trade_id=trade.id, native_order_id=order.id,
                            native_order=order.to_json(trade.entry_side, minified=False))
            return None

        def check_order_cancel(engine, trade, order, current_time):
            before = pending_entry(trade, order, current_time)
            result = originals["check_order_cancel"](engine, trade, order, current_time)
            if before is not None and result is not None:
                active["entry_terminations"].append(dict(before, reason="NATIVE_ENTRY_TIMEOUT"))
            return result

        def check_order_replace(engine, trade, order, current_time, row):
            before = pending_entry(trade, order, current_time)
            prior_ids = {item.id for item in trade.orders} if before is not None else set()
            result = originals["check_order_replace"](engine, trade, order, current_time, row)
            if before is not None and all(item is not order for item in trade.orders):
                replacement_ids = [item.id for item in trade.orders
                                   if item.id not in prior_ids and item.side == trade.entry_side]
                active["entry_terminations"].append(dict(before, reason="NATIVE_ENTRY_CANCEL_OR_REPLACE",
                                                         replacement_native_order_ids=replacement_ids))
            return result

        def cancel_open_orders(engine, trade, current_time):
            pending = [(order, pending_entry(trade, order, current_time)) for order in trade.orders]
            result = originals["cancel_open_orders"](engine, trade, current_time)
            for order, before in pending:
                if before is not None and all(item is not order for item in trade.orders):
                    active["entry_terminations"].append(dict(before, reason="NATIVE_CANCEL_OPEN_ORDERS"))
            return result

        def handle_left_open(engine, open_trades, data):
            pending = []
            if active is not None:
                for trades in open_trades.values():
                    for trade in trades:
                        if trade.has_open_orders and trade.nr_of_successful_entries == 0:
                            for order in trade.orders:
                                before = pending_entry(trade, order, active["end_date"])
                                if before is not None:
                                    pending.append((trade, before))
            result = originals["handle_left_open"](engine, open_trades, data)
            for trade, before in pending:
                if all(item is not trade for item in open_trades.get(trade.pair, ())):
                    active["entry_terminations"].append(dict(before, reason="NATIVE_WINDOW_END_DISCARD"))
            return result

        def loop(engine, row, pair, current_time, trade_dir, can_enter):
            nonlocal entry_context
            def orders():
                return {(trade.id, order.id): order.to_json(trade.entry_side,minified=False)
                    for trade in LocalTrade.bt_trades_open_pp[pair] for order in trade.orders}
            before = orders()
            previous_entry = entry_context
            events, checks = [], []
            stacking = engine._position_stacking
            entry_context = None if trade_dir is None else (engine, pair, row, trade_dir, events, checks)
            try:
                result = originals["backtest_loop"](engine, row, pair, current_time, trade_dir, can_enter)
            finally:
                entry_context = previous_entry
            after = orders()
            terminations = active["entry_terminations"]
            active["entry_terminations"] = []
            if trade_dir is not None or before != after or terminations:
                lock_check = ("NOT_REACHED" if not checks else "LOCKED" if checks == [True]
                              else "CLEAR" if checks == [False] else UNKNOWN)
                tick = active.get("loop_tick")
                origin = (tick[4] if tick and tick[0] is engine and tick[1] == current_time
                          and tick[2] == pair and tick[3] is row else None)
                processed_at = _at(current_time)
                row_time = row[B.DATE_IDX] if isinstance(row, (list, tuple)) and len(row) > B.DATE_IDX else None
                source_at = alignment = UNKNOWN
                if isinstance(row_time, datetime) and row_time.utcoffset() is not None:
                    source_at = _at(row_time)
                    alignment = "ALIGNED" if source_at == processed_at else "MISALIGNED"
                emit(dict(kind="OUTCOME", pair=pair, at=processed_at, direction=trade_dir,
                    consumed_candle_at=source_at, candle_time_alignment=alignment,
                    entry_decision_origin=origin or UNKNOWN,
                    entry_events=events, entry_gate={"pair_lock_check": lock_check, "position_stacking": stacking},
                    can_enter=can_enter, order_state_changed=before != after,
                    new_order_ids=[list(key) for key in after.keys()-before.keys()],
                    changed_orders=[dict(trade_id=key[0],native_order=value) for key,value in after.items()
                        if before.get(key) != value],
                    removed_order_ids=[list(key) for key in before.keys()-after.keys()],
                    unobserved_rejection_reason=UNKNOWN if trade_dir and before == after else None,
                    outcome="NATIVE_PROCESSING_OBSERVED_NOT_A_VENUE_FILL",
                    **({"entry_order_terminations": terminations} if terminations else {})))
            return result

        try:
            for name, method in zip(names, (backtest, ohlcv, generator, loop, enter_trade, collate_rejected,
                                            check_order_cancel, check_order_replace, cancel_open_orders,
                                            handle_left_open, detail_ticks, evaluate_entry)):
                setattr(B.Backtesting, name, method)
            B.PairLocks.is_pair_locked = staticmethod(observe_pair_lock)
            yield
        finally:
            B.PairLocks.is_pair_locked = pair_lock_descriptor
            for name, method in originals.items():
                setattr(B.Backtesting, name, method)


@contextmanager
def precise_sdk_json_candles():
    """Decode the frozen archive without moving a price across its exchange tick."""
    from freqtrade.data.history.datahandlers import jsondatahandler

    original = jsondatahandler.read_json
    jsondatahandler.read_json = partial(original, precise_float=True)
    try:
        yield
    finally:
        jsondatahandler.read_json = original


def run(path, binding):
    """Run the explicit, source-pinned backtest observation entry point."""
    import sys
    from freqtrade.main import main
    if sys.argv[1:2] != ["backtesting"]:
        raise ValueError("observation_backtesting_only")
    decoder = nullcontext()
    if set(binding).intersection(('backtest_valuation_grid', 'generated_return_costs', 'coarse_replay')):
        decoder = precise_sdk_json_candles()
    with decoder, observe_backtests(path, binding):
        code = main(sys.argv[1:])
    raise SystemExit(code)


def read_observation(path, *, binding, initial_capital, final_balance,
        grid_step_seconds=None, expected_window=None, engine='2026.10', source=None):
    """Stream the original; optionally select exact UTC grid points, never interpolate.

    The default native path retains its original shape. A coarser requested
    grid keeps the same INITIAL and native force-exit endpoints. Missing or
    unknown native points cannot disappear through calendar selection.
    """
    from datetime import datetime, timedelta
    if observation_engine(binding) != engine:
        raise ValueError('observation_engine_binding')
    path = Path(path)
    if source is None and (path.is_symlink() or not 0 < path.stat().st_size <= MAX_BYTES):
        raise ValueError("observation_artifact_bound")
    digest = hashlib.sha256()
    header = end = first_point = last_point = previous_at = None
    by_time, counts, count = {}, {}, 0
    native_points = native_unknown = native_missing = raw_unknown = terminal_reconciled = 0
    invalid_equity_records = 0
    def pairs(rows):
        result = {}
        for key,value in rows:
            if key in result:raise ValueError('observation_duplicate_json_key')
            result[key] = value
        return result
    def nonfinite(_):raise ValueError('observation_nonfinite_json')
    with open_observation(path, binding, source) as stream:
        while raw := stream.readline(1024*1024+1):
            if len(raw) > 1024*1024 or not raw.endswith(b"\n") or end is not None:
                raise ValueError("observation_line_or_tail")
            row = json.loads(raw,object_pairs_hook=pairs,parse_constant=nonfinite)
            kind = row["kind"]
            if type(kind) is not str or kind not in ('HEADER','COVERAGE','POINT','SIGNAL','OUTCOME','NATIVE_TRADE_FINAL','END'):
                raise ValueError('observation_record_kind')
            if kind == "END":
                if row["records"] != count or row["sha256"] != digest.hexdigest():
                    raise ValueError("observation_end_binding")
                end = row
                continue
            if header is None:
                if kind != "HEADER" or row["schema_version"] != 1 or row["binding"] != binding:
                    raise ValueError("observation_header_binding")
                header = row
                start, finish = [datetime.fromisoformat(header[k]) for k in ("start", "end")]
                seconds = header['step_seconds']
                if (type(seconds) is not int or not 1 <= seconds <= 86400
                        or header['capital_basis'] != 'ALL_COMMITTED_ACCOUNT_CAPITAL'
                        or header['engine'] != engine or start.tzinfo is None or finish.tzinfo is None
                        or not start < finish):
                    raise ValueError('observation_grid_contract')
                native_step = timedelta(seconds=seconds)
                target = seconds if grid_step_seconds is None else grid_step_seconds
                if (type(target) is not int or not seconds <= target <= 86400 or target % seconds):
                    raise ValueError('observation_projection_grid_contract')
                step = timedelta(seconds=target)
                if target > seconds:
                    # Use the same financial-value contract as the statistics
                    # consumer; a rejected native value cannot be washed out.
                    from producer.research_evaluation import _decimal, EvidenceError
                if (finish-start) % native_step or (finish-start)//step > 100000:
                    raise ValueError('observation_grid_contract')
                if grid_step_seconds is not None:
                    epoch = datetime(1970,1,1,tzinfo=timezone.utc)
                    if (start-epoch) % step or (finish-epoch) % step:
                        raise ValueError('observation_projection_boundary_not_on_grid')
                if expected_window is not None:
                    if (type(expected_window) not in (list,tuple) or len(expected_window)!=2
                            or any(type(x)is not str for x in expected_window)):
                        raise ValueError('observation_expected_window')
                    expected = [datetime.fromisoformat(x.replace('Z','+00:00')) for x in expected_window]
                    if expected != [start,finish]:
                        raise ValueError('observation_effective_window_mismatch')
            elif kind == "HEADER":
                raise ValueError("observation_duplicate_header")
            digest.update(raw)
            count += 1
            counts[kind] = counts.get(kind, 0)+1
            if kind == 'SIGNAL' and (row['flags'][0] or row['flags'][2]):
                counts['RAW_ENTRY_SIGNALS'] = counts.get('RAW_ENTRY_SIGNALS',0)+1
            if kind == "POINT":
                at = datetime.fromisoformat(row['at'])
                if (row['phase'] not in ('INITIAL','BEFORE_BAR','FINAL')
                        or row['phase']=='INITIAL' and (first_point is not None or at!=start)
                        or row['phase']=='FINAL' and at!=finish
                        or first_point is None and row['phase']!='INITIAL'):
                    raise ValueError('observation_point_phase_or_boundary')
                replacement = (last_point is not None and row['at']==last_point['at']
                    and at==finish and row['phase']=='FINAL' and last_point['phase']=='BEFORE_BAR')
                if (at.tzinfo is None or not start <= at <= finish or (at-start) % native_step
                        or previous_at is not None and (at < previous_at or at==previous_at and not replacement)):
                    raise ValueError('observation_point_order_or_grid')
                unknown = bool(row.get('gaps',[])) or row['equity_usdt']==UNKNOWN
                raw_unknown += int(unknown)
                if not unknown:
                    _number(row['equity_usdt'])
                    if target > seconds:
                        try:_decimal(row['equity_usdt'],'NATIVE_EQUITY_NOT_USABLE',positive=True)
                        except EvidenceError:invalid_equity_records += 1
                if replacement:
                    prior_unknown = bool(last_point.get('gaps',[])) or last_point['equity_usdt']==UNKNOWN
                    native_unknown -= int(prior_unknown)
                    terminal_reconciled += int(prior_unknown and not unknown)
                else:
                    native_points += 1
                    if previous_at is not None:
                        native_missing += (at-previous_at)//native_step-1
                native_unknown += int(unknown)
                if first_point is None:first_point=row
                if not (at-start) % step:by_time[at]=row
                last_point,previous_at=row,at
    if end is None or header is None or first_point is None:
        raise ValueError("observation_incomplete")
    if (Decimal(header["initial_capital_usdt"]) != Decimal(str(initial_capital))
            or Decimal(end["final_balance"]) != Decimal(str(final_balance))):
        raise ValueError("observation_capital_binding")
    if first_point['phase'] != 'INITIAL' or last_point['phase'] != 'FINAL':
        raise ValueError('observation_boundary_contract')
    if (first_point['at'] != header['start'] or last_point['at'] != header['end']
            or Decimal(first_point['equity_usdt']) != Decimal(header['initial_capital_usdt'])
            or last_point['equity_usdt'] != UNKNOWN and
                Decimal(last_point['equity_usdt']) != Decimal(end['final_balance'])):
        raise ValueError('observation_equity_boundary_binding')
    path_rows = []
    at = start
    while at <= finish:
        point = by_time.get(at)
        missing = point.get('gaps',[]) if point else ['COMMON_TIME_OBSERVATION_MISSING']
        if target > seconds and (native_missing or native_unknown):
            missing = list(missing)+['NATIVE_SOURCE_INCOMPLETE_NO_GAP_DROPPING']
        if target > seconds and invalid_equity_records:
            missing = list(missing)+['NATIVE_EQUITY_NOT_USABLE']
        equity = point['equity_usdt'] if point and not missing else UNKNOWN
        path_rows.append(dict(at=at.isoformat(), equity_usdt=equity, missing=missing,
            basis=('PRE_INITIAL_EVENTS_FLAT_CAPITAL' if at == start else
                'POST_NATIVE_FORCE_EXIT_AT_END' if at == finish else 'PRE_CURRENT_TIME_EVENTS_AT_OPEN'),
            capital_basis=header["capital_basis"]))
        at += step
    result = dict(status="SUPPLIED_NATIVE_BACKTEST_OBSERVATION_ONLY", equity_path=path_rows,
        start=header['start'], end=header['end'],
        grid_step_seconds=target, counts=counts, ranking_allowed=False,
        execution=header["execution"], limitations=["SIMULATED_FILLS_AND_COST_ASSUMPTIONS",
            "PARTIAL_OPEN_POSITIONS_UNKNOWN", "NATIVE_REJECTION_CAUSE_MAY_BE_UNKNOWN",
            "OOS_AND_TARGET_VOL_SCALING_NOT_VERIFIED"],
        unknown_points=sum(p["equity_usdt"] == UNKNOWN for p in path_rows))
    if grid_step_seconds is not None:
        result.update(native_grid_step_seconds=seconds, projection=dict(
            method='EXACT_UTC_POINTS_SAME_NATIVE_ENDPOINTS_NO_INTERPOLATION',
            native_points=native_points,native_unknown_points=native_unknown,
            native_missing_points=native_missing,retained_points=len(path_rows),
            raw_unknown_records=raw_unknown,terminal_reconciled_unknown_points=terminal_reconciled,
            native_invalid_equity_records=invalid_equity_records))
    return result
