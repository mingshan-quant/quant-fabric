"""Pure offline accounting for supplied linear-USDM events, never a ranking.

``evaluate_events`` accepts schema_version=1, capital_basis=
ALL_COMMITTED_ACCOUNT_CAPITAL, initial_state=FLAT, initial_capital_usdt,
as_of and events. Capital includes idle cash and every leg; it is not margin.
Quantities are base units in one-way positions, prices/fees/capital are USDT.
Numbers are finite decimal strings. Initial positions, rebates, liquidation,
external cash flows and completeness of the supplied stream are not inferred.

Every event has source/scope/kind/event_id/at. Source is the economic venue,
not a storage-copy reference; scope identifies its position/receipt ledger.
Mirrored copies must retain the same original identity. Different venues have
independent positions, marks and receipt identities, even with equal IDs.
Receipt identity also includes symbol: trade IDs need not be cross-market IDs.
received_at is transport metadata, validated but not an economic conflict.
Fill IDs must be the venue's economic trade identity, never a transport nonce.
One rate-based funding settlement per venue/scope/symbol/instant is allowed;
multiple cash-income receipts must first be reconciled to that settlement.
FILL requires symbol/side/quantity/price/price_basis=ACTUAL_FILL/fee_usdt and
fill_source_ref/fee_source_ref. FUNDING requires basis=ACTUAL_SETTLEMENT,
symbol/rate/mark_price and settlement_source_ref/rate_source_ref/mark_source_ref.
MARK requires symbol/price/source_ref. ORDER requires symbol/status
(UNFILLED or UNKNOWN)/requested_quantity/reason/source_ref and never fills.

Input order must be chronological. Same-position, same-time financial events
with a FILL require strictly increasing order integers and ordering_ref evidence.
Independent positions and common-as_of marks commute; conflicting same-time
marks for one position are rejected.
An optional decision={at, inputs:[{available_at, source_ref}]} is checked at
decision time; a later fill/received_at is a result, not a decision input.
Missing or conflicting evidence raises EvidenceError without side effects.
Unknown order outcomes or missing common-as_of marks return UNKNOWN PnL.
An optional valuation_grid={start,end,step_seconds} emits a fixed UTC path.
Its initial point is the supplied flat capital BEFORE start-time events; later
points include all events through that instant. Open legs need exact-time marks.
Missing points stay UNKNOWN, including each adjacent return; none are dropped.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
import json
import math
import random
import re
import statistics


UNKNOWN = "UNKNOWN"
CAPITAL_BASIS = "ALL_COMMITTED_ACCOUNT_CAPITAL"
LIMITATIONS = (
    "TARGET_VOLATILITY_SCALING_NOT_IMPLEMENTED",
    "OOS_PROTOCOL_AND_SEALED_WINDOW_NOT_VERIFIED",
    "FULL_EXECUTION_COST_AND_EVENT_STREAM_COMPLETENESS_NOT_VERIFIED",
    "CANDIDATE_SHARPE_LOWER_BOUND_NOT_VERIFIED",
)


class EvidenceError(ValueError):
    """Supplied facts cannot safely define the requested replay."""


def _need(condition, reason):
    if not condition:
        raise EvidenceError(reason)


def _text(value, name):
    _need(type(value) is str and 0 < len(value) <= 256 and value == value.strip(), name)
    return value


def _decimal(value, name, *, positive=False, nonnegative=False):
    _need(type(value) is str and 0 < len(value) <= 80 and value == value.strip(), name)
    try:
        number = Decimal(value)
    except InvalidOperation as error:
        raise EvidenceError(name) from error
    _need(number.is_finite() and (not number or -30 <= number.adjusted() <= 30), name)
    _need(not positive or number > 0, name)
    _need(not nonnegative or number >= 0, name)
    return number


def _time(value, name):
    _text(value, name)
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise EvidenceError(name) from error
    _need(result.tzinfo is not None and result.utcoffset() is not None, name)
    return result.astimezone(timezone.utc)


def _number(value):
    return "0" if value == 0 else format(value, "f")


def _keys(value, required, optional=()):
    _need(type(value) is dict and set(required) <= set(value)
          and set(value) <= set(required) | set(optional), "schema_keys")


def _decision(event, at):
    if "received_at" in event:
        _need(_time(event["received_at"], "received_at") >= at, "receipt_before_event")
    if "decision" not in event:
        return
    decision = event["decision"]
    _keys(decision, ("at", "inputs"))
    decided = _time(decision["at"], "decision_at")
    _need(decided <= at, "event_before_decision")
    _need(type(decision["inputs"]) is list and bool(decision["inputs"]), "decision_inputs_required")
    for item in decision["inputs"]:
        _keys(item, ("available_at", "source_ref"))
        _text(item["source_ref"], "decision_input_source_ref")
        _need(_time(item["available_at"], "input_available_at") <= decided,
              "decision_input_from_future")


@dataclass
class _Position:
    quantity: Decimal = Decimal(0)
    entry: Decimal = Decimal(0)

    def fill(self, delta, price):
        old = self.quantity
        realized = Decimal(0)
        if not old or old * delta > 0:
            self.entry = (abs(old) * self.entry + abs(delta) * price) / (abs(old) + abs(delta))
        else:
            realized = min(abs(old), abs(delta)) * (price - self.entry) * (1 if old > 0 else -1)
            if abs(delta) > abs(old):
                self.entry = price
        self.quantity += delta
        if not self.quantity:
            self.entry = Decimal(0)
        return realized


def evaluate_events(document):
    """Replay supplied facts with Decimal; return JSON-compatible accounting only.

    No I/O, implicit fills, scheduled funding accrual, or order permissions.
    A supplied slippage_reference is diagnostic: the actual fill price already
    contains price impact, so the diagnostic is never deducted from cash.
    """
    with localcontext() as context:
        context.prec = 50
        return _evaluate(document)


def _evaluate(document):
    _keys(document, ("schema_version", "capital_basis", "initial_state", "initial_capital_usdt",
                     "as_of", "events"), ("ordering_ref", "valuation_grid"))
    _need(type(document["schema_version"]) is int and document["schema_version"] == 1, "schema_version")
    _need(document["capital_basis"] == CAPITAL_BASIS, "all_committed_capital_required")
    _need(document["initial_state"] == "FLAT", "flat_initial_state_required")
    initial = _decimal(document["initial_capital_usdt"], "initial_capital_usdt", positive=True)
    as_of = _time(document["as_of"], "as_of")
    events = document["events"]
    _need(type(events) is list and len(events) <= 100_000, "events_bound")
    if "ordering_ref" in document:
        _text(document["ordering_ref"], "ordering_ref")
    grid = document.get("valuation_grid")
    grid_start = next_point = step = None
    if grid is not None:
        _keys(grid, ("start", "end", "step_seconds"))
        grid_start = next_point = _time(grid["start"], "grid_start")
        end = _time(grid["end"], "grid_end")
        seconds = grid["step_seconds"]
        _need(type(seconds) is int and 1 <= seconds <= 86400 and next_point < end == as_of,
              "valuation_grid_scope")
        step = timedelta(seconds=seconds)
        _need((end-next_point) % step == timedelta(0) and (end-next_point) // step <= 100_000,
              "valuation_grid_alignment_or_batch_bound")
    positions, marks, seen, records, missing = {}, {}, {}, [], []
    unknown_positions, financial_order, settlements = set(), {}, set()
    cash = initial
    realized_total = fees_total = funding_total = Decimal(0)
    turnover = positive_realized_gains = Decimal(0)
    duplicates = 0
    previous_at = None
    equity_path, previous_equity = [], None

    def sample(at):
        nonlocal previous_equity
        equity, _, gaps = _valuation(positions, marks, unknown_positions, cash, at, missing)
        rate = (equity / previous_equity - 1 if equity is not None
                and previous_equity is not None and previous_equity > 0 else None)
        equity_path.append(dict(at=at.isoformat().replace("+00:00", "Z"),
            basis="PRE_INITIAL_EVENTS_FLAT_CAPITAL" if not equity_path else "POST_ALL_EVENTS_AT_GRID_TIME",
            equity_usdt=_number(equity) if equity is not None else UNKNOWN,
            recorded_cash_usdt=_number(cash),
            return_on_previous_equity=_number(rate) if rate is not None else UNKNOWN,
            missing=gaps))
        previous_equity = equity
    if grid is not None:
        sample(next_point)
        next_point += step
    common = {"source", "scope", "kind", "event_id", "at"}
    fields = {
        "FILL": {"symbol", "side", "quantity", "price", "price_basis", "fee_usdt",
                 "fill_source_ref", "fee_source_ref"},
        "FUNDING": {"symbol", "basis", "rate", "mark_price", "settlement_source_ref",
                    "rate_source_ref", "mark_source_ref"},
        "MARK": {"symbol", "price", "source_ref"},
        "ORDER": {"symbol", "status", "requested_quantity", "reason", "source_ref"},
    }
    for event in events:
        _need(type(event) is dict, "event_schema")
        identity = tuple(_text(event.get(k), "event_identity") for k in ("source", "scope", "kind", "event_id"))
        kind = identity[2]
        _need(kind in fields, "event_kind")
        optional = {"order", "received_at"}
        if kind in ("FILL", "ORDER"):
            optional.add("decision")
        if kind == "FILL":
            optional.update(("requested_quantity", "slippage_reference"))
        _keys(event, common | fields[kind], optional)
        symbol = _text(event["symbol"], "symbol")
        _need(re.fullmatch(r"[A-Z0-9]{1,24}USDT", symbol) is not None, "linear_usdm_symbol")
        identity = identity[:3] + (symbol, identity[3])
        at = _time(event["at"], "event_at")
        _need(at <= as_of, "event_after_as_of")
        _decision(event, at)
        try:
            encoded = json.dumps(event, sort_keys=True, separators=(",", ":"), allow_nan=False)
            economic = json.dumps({k:v for k,v in event.items() if k != "received_at"},
                                  sort_keys=True, separators=(",", ":"), allow_nan=False)
        except (ValueError, TypeError) as error:
            raise EvidenceError("event_json") from error
        if identity in seen:
            _need(seen[identity] == economic, "event_identity_conflict")
            duplicates += 1
            continue
        if grid is not None:
            _need(at >= grid_start, "event_before_grid_initial_flat_state")
            # Finish every event at an instant before valuing that instant.
            # A missing open-leg mark is not forward-filled to the next grid.
            while next_point < at:
                sample(next_point)
                next_point += step
        order = event.get("order")
        if order is not None:
            _need(type(order) is int and order >= 0, "event_order")
        if previous_at is not None:
            _need(at >= previous_at, "events_not_chronological")
        key = (event["source"], event["scope"], symbol)
        if kind == "FUNDING":
            settlement_key = (key, at)
            _need(settlement_key not in settlements, "settlement_identity_ambiguous")
            settlements.add(settlement_key)
        if kind in ("FILL", "FUNDING"):
            prior = financial_order.get(key)
            ordered, has_fill = order is not None, kind == "FILL"
            if prior is not None and prior[0] == at:
                ordered = prior[2] and order is not None and order > prior[1]
                has_fill = has_fill or prior[3]
                if has_fill:
                    _need("ordering_ref" in document and ordered, "event_order_evidence_required")
            financial_order[key] = (at, order, ordered, has_fill)
        position = positions.setdefault(key, _Position())
        delta_cash = realized = fee = funding = Decimal(0)
        effect = {}
        if kind == "FILL":
            _need(key not in unknown_positions, "fill_position_unknown")
            _need(event["side"] in ("BUY", "SELL") and event["price_basis"] == "ACTUAL_FILL", "actual_fill_required")
            quantity = _decimal(event["quantity"], "fill_quantity", positive=True)
            price = _decimal(event["price"], "fill_price", positive=True)
            fee = _decimal(event["fee_usdt"], "explicit_fee_usdt", nonnegative=True)
            _text(event["fill_source_ref"], "fill_source_ref")
            _text(event["fee_source_ref"], "fee_source_ref")
            if "requested_quantity" in event:
                _need(quantity <= _decimal(event["requested_quantity"], "requested_quantity", positive=True),
                      "filled_exceeds_requested")
            delta = quantity if event["side"] == "BUY" else -quantity
            realized = position.fill(delta, price)
            turnover += quantity * price
            delta_cash = realized - fee
            effect["slippage_diagnostic_usdt"] = UNKNOWN
            if "slippage_reference" in event:
                reference = event["slippage_reference"]
                _keys(reference, ("price", "at", "available_at", "source_ref"))
                _text(reference["source_ref"], "slippage_source_ref")
                _need(_time(reference["at"], "slippage_at") <= _time(reference["available_at"], "slippage_available_at") <= at,
                      "slippage_reference_from_future")
                benchmark = _decimal(reference["price"], "slippage_reference_price", positive=True)
                effect["slippage_diagnostic_usdt"] = _number(delta * (price - benchmark))
        elif kind == "FUNDING":
            _need(key not in unknown_positions, "funding_position_unknown")
            _need(event["basis"] == "ACTUAL_SETTLEMENT", "actual_settlement_required")
            for field in ("settlement_source_ref", "rate_source_ref", "mark_source_ref"):
                _text(event[field], field)
            rate = _decimal(event["rate"], "settlement_rate")
            price = _decimal(event["mark_price"], "settlement_mark_price", positive=True)
            funding = -position.quantity * price * rate
            delta_cash = funding
            effect["settled_quantity"] = _number(position.quantity)
        elif kind == "MARK":
            _text(event["source_ref"], "mark_source_ref")
            price = _decimal(event["price"], "mark_price", positive=True)
            prior_mark = marks.get(key)
            _need(prior_mark is None or prior_mark[0] != at or prior_mark[1] == price,
                  "same_time_mark_conflict")
            marks[key] = (at, price)
        else:
            _need(event["status"] in ("UNFILLED", "UNKNOWN"), "order_status")
            _decimal(event["requested_quantity"], "requested_quantity", positive=True)
            _text(event["reason"], "order_reason")
            _text(event["source_ref"], "order_source_ref")
            if event["status"] == "UNKNOWN":
                missing.append("UNKNOWN_ORDER_OUTCOME:" + "/".join(identity))
                unknown_positions.add(key)
        cash += delta_cash
        realized_total += realized
        fees_total += fee
        funding_total += funding
        positive_realized_gains += max(realized, Decimal(0)) + max(funding, Decimal(0))
        effect.update(cash_delta_usdt=_number(delta_cash), realized_price_pnl_usdt=_number(realized),
                      fee_usdt=_number(fee), funding_cash_usdt=_number(funding))
        records.append(dict(original=json.loads(encoded), effect=effect))
        seen[identity] = economic
        previous_at = at
    if grid is not None:
        while next_point <= as_of:
            sample(next_point)
            next_point += step
    equity, position_rows, final_missing = _valuation(
        positions, marks, unknown_positions, cash, as_of, missing)
    return dict(schema_version=1, scope="SUPPLIED_LINEAR_USDM_EVENTS_ONLY_NOT_COMPLETE_ACCOUNT_PROOF",
        status="KNOWN_ACCOUNTING_ONLY" if equity is not None else UNKNOWN, ranking_allowed=False,
        arithmetic="DECIMAL_PRECISION_50_NO_VENUE_ROUNDING", capital_basis=CAPITAL_BASIS,
        initial_capital_usdt=_number(initial), recorded_cash_usdt=_number(cash),
        realized_price_pnl_usdt=_number(realized_total), fees_usdt=_number(fees_total),
        funding_cash_usdt=_number(funding_total),
        executed_notional_usdt=_number(turnover),
        turnover_on_initial_committed_capital=_number(turnover/initial),
        fees_on_executed_notional=_number(fees_total/turnover) if turnover else UNKNOWN,
        fees_on_positive_realized_gains=(_number(fees_total/positive_realized_gains)
            if positive_realized_gains else UNKNOWN),
        fee_ratio_scope="USDT_COMMISSION; POSITIVE_REALIZED_PRICE_AND_FUNDING_GAINS_EXCLUDE_UNREALIZED",
        cumulative_trial_count="UNKNOWN_REQUIRES_ORIGINAL_EXPERIMENT_LEDGER",
        equity_usdt=_number(equity) if equity is not None else UNKNOWN,
        net_pnl_usdt=_number(equity-initial) if equity is not None else UNKNOWN,
        return_on_committed_capital=_number((equity-initial)/initial) if equity is not None else UNKNOWN,
        positions=position_rows, events=records, duplicate_events=duplicates,
        equity_path=equity_path,
        equity_path_scope="SUPPLIED_GRID_ONLY_NO_GAP_FILL_NOT_PROOF_OF_STREAM_COMPLETENESS",
        accounting_missing=final_missing, missing=list(LIMITATIONS)+final_missing)


def _valuation(positions, marks, unknown_positions, cash, at, order_missing):
    """One valuation for terminal accounting and every optional calendar point."""
    unrealized, position_rows, missing = Decimal(0), [], list(order_missing)
    for key, position in sorted(positions.items()):
        source, scope, symbol = key
        if not position.quantity and key not in unknown_positions:
            continue
        mark = marks.get(key)
        mark_complete = mark is not None and mark[0] == at
        if not mark_complete:
            missing.append("COMMON_AS_OF_MARK_REQUIRED:" + "/".join(key))
        complete = mark_complete and key not in unknown_positions
        pnl = position.quantity * (mark[1] - position.entry) if complete else None
        if complete:
            unrealized += pnl
        uncertain = key in unknown_positions
        position_rows.append(dict(source=source, scope=scope, symbol=symbol,
            signed_quantity=UNKNOWN if uncertain else _number(position.quantity),
            recorded_signed_quantity=_number(position.quantity),
            entry_price=UNKNOWN if uncertain else _number(position.entry), mark_price=_number(mark[1]) if complete else UNKNOWN,
            unrealized_pnl_usdt=_number(pnl) if complete else UNKNOWN))
    equity = cash + unrealized if not missing else None
    return equity, position_rows, missing


def _path_observations(equity_path, grid_step_seconds, valuation_convention):
    """One calendar/whole-capital interpretation for both IS sizing and scores."""
    _need(type(grid_step_seconds) is int and 1 <= grid_step_seconds <= 86400, "SHARPE_GRID_STEP")
    _need(valuation_convention in ("POST_ALL_GRID_EVENTS", "NATIVE_PRE_BAR_WITH_TERMINAL_FORCE_EXIT"),
          "UNKNOWN_VALUATION_CONVENTION")
    _need(type(equity_path) is list and 2 <= len(equity_path) <= 100001, "SHARPE_PATH_LENGTH")
    times, values = [], []
    for index, row in enumerate(equity_path):
        _need(type(row) is dict and type(row.get("missing")) is list
              and not row["missing"] and type(row.get('gaps',[])) is list and not row.get('gaps',[])
              and row.get("equity_usdt") != UNKNOWN, "EQUITY_PATH_GAP")
        expected = "PRE_INITIAL_EVENTS_FLAT_CAPITAL" if index == 0 else "POST_ALL_EVENTS_AT_GRID_TIME"
        if valuation_convention == "NATIVE_PRE_BAR_WITH_TERMINAL_FORCE_EXIT" and index:
            expected = ("POST_NATIVE_FORCE_EXIT_AT_END" if index == len(equity_path)-1
                        else "PRE_CURRENT_TIME_EVENTS_AT_OPEN")
        _need(row.get("basis") == expected, "SHARPE_BOUNDARY_BASIS")
        at = _time(row["at"], "SHARPE_POINT_TIME")
        _need(not times or at-times[-1] == timedelta(seconds=grid_step_seconds),
              "SHARPE_CALENDAR_GAP_OR_ORDER")
        times.append(at)
        values.append(_decimal(row["equity_usdt"], "SHARPE_EQUITY_NOT_POSITIVE", positive=True))
    with localcontext() as context:
        context.prec = 50
        returns = [float(b/a-1) for a,b in zip(values, values[1:])]
    _need(all(math.isfinite(x) for x in returns), "SHARPE_NONFINITE_RETURNS")
    return times, values, returns


def is_risk_scale(equity_path, *, grid_step_seconds, target_annual_volatility,
                  valuation_convention="POST_ALL_GRID_EVENTS", data_use="IS_ENGINEERING"):
    """An IS-only stake multiplier plan; never multiply closed PnL or size LIVE.

    The original engine must reexecute quantities, precision, cash, costs and
    skipped opportunities. Realized risk can differ from the requested target.
    This pure function cannot certify preregistration or the input's provenance;
    the existing caller checks its frozen window and originals before reading.
    """
    result = dict(status=UNKNOWN, ranking_allowed=False, applied=False,
        quantity_reexecution_required=True, valuation_convention=valuation_convention,
        data_use=data_use, observed_annualized_volatility=UNKNOWN,
        target_annualized_volatility=UNKNOWN, planned_multiplier=UNKNOWN)
    try:
        _need(data_use in ("IS_ENGINEERING", "PREREGISTERED_IS"), "IS_SCALE_REQUIRES_IS_DATA_USE")
        target = float(_decimal(target_annual_volatility, "IS_TARGET_VOLATILITY", positive=True))
        _, _, returns = _path_observations(equity_path,grid_step_seconds,valuation_convention)
        _need(len(returns) >= 2, "IS_VOLATILITY_INSUFFICIENT_RETURNS")
        volatility = statistics.stdev(returns)*math.sqrt(365*86400/grid_step_seconds)
        _need(math.isfinite(volatility) and volatility > 0, "IS_VOLATILITY_UNDEFINED")
        multiplier = target/volatility
        _need(math.isfinite(multiplier) and multiplier > 0, "IS_SCALE_NONFINITE")
        result.update(status="IS_SCALE_PLAN_ONLY", observed_annualized_volatility=volatility,
            target_annualized_volatility=target, planned_multiplier=multiplier)
    except (EvidenceError, KeyError, TypeError, ValueError, OverflowError) as error:
        result['reason'] = str(error)
    return result


def path_statistics(equity_path, *, grid_step_seconds, block_periods, bootstrap_samples, seed,
                    valuation_convention="POST_ALL_GRID_EVENTS"):
    """Conditional supplied-path statistics, never a ranking or OOS proof.

    Recompute simple returns from TOTAL committed equity, including idle cash;
    never use trade margins, recorded cash alone, or caller-provided returns.
    Every calendar point is required. Annualization is 365 UTC days, risk-free
    return zero. Drawdown is only on this grid, not an intrabar/tick guarantee.

    Moving blocks preserve their internal time order; uniformly sample starts
    from 0..N-L, concatenate blocks and cut the last one to N. Lower bound is
    the type-7 linear empirical 5% quantile of ALL bootstrap Sharpe scores.
    Undefined samples make the bound UNKNOWN; they are never deleted. This
    estimator does not apply target-volatility sizing or verify input coverage,
    stationarity, frozen selection, future availability, costs or independence.
    """
    result = dict(status=UNKNOWN, ranking_allowed=False,
        scope="SUPPLIED_PATH_STATISTICS_ONLY_NOT_RISK_NORMALIZED_OR_OOS_VERIFIED",
        method="MOVING_BLOCK_BOOTSTRAP_ANNUALIZED_SHARPE",
        valuation_convention=valuation_convention,
        grid_step_seconds=grid_step_seconds if type(grid_step_seconds) is int else UNKNOWN,
        block_periods=block_periods if type(block_periods) is int else UNKNOWN,
        bootstrap_samples=bootstrap_samples if type(bootstrap_samples) is int else UNKNOWN,
        seed=seed if type(seed) is int else UNKNOWN, risk_free_return=0,
        point_sharpe=UNKNOWN, sharpe_lower_5pct=UNKNOWN,
        max_drawdown_on_grid=UNKNOWN, undefined_bootstrap_samples=0)
    try:
        _need(type(grid_step_seconds) is int and 1 <= grid_step_seconds <= 86400,
              "SHARPE_GRID_STEP")
        _need(type(block_periods) is int and block_periods >= 1, "SHARPE_BLOCK_PERIODS")
        _need(type(bootstrap_samples) is int and 2 <= bootstrap_samples <= 10000,
              "SHARPE_BOOTSTRAP_SAMPLES")
        _need(type(seed) is int and 0 <= seed < 2**64, "SHARPE_SEED")
        times, values, returns = _path_observations(equity_path,grid_step_seconds,valuation_convention)
        # Same precision as event replay; keep all timestamps and returns.
        with localcontext() as context:
            context.prec = 50
            peak = values[0]
            drawdown = Decimal(0)
            for equity in values:
                peak = max(peak, equity)
                drawdown = max(drawdown, (peak-equity)/peak)
        _need(all(math.isfinite(x) for x in returns), "SHARPE_NONFINITE_RETURNS")
        n = len(returns)
        annual_periods = 365 * 86400 / grid_step_seconds
        result.update(observations=n, annual_periods=annual_periods,
            nonoverlapping_blocks=n//block_periods, max_drawdown_on_grid=float(drawdown),
            start=times[0].isoformat(), end=times[-1].isoformat())
        if not any(returns):
            result["reason"] = "FLAT_CASH_BASELINE_EXCLUDED"
            return result
        _need(n >= 2*block_periods and n >= 2, "INSUFFICIENT_BLOCK_COVERAGE")

        def sharpe(rows):
            scale = statistics.stdev(rows)
            return (statistics.fmean(rows) / scale * math.sqrt(annual_periods)
                    if scale > 0 else None)

        point = sharpe(returns)
        _need(point is not None and math.isfinite(point), "ZERO_SAMPLE_VARIANCE")
        result["point_sharpe"] = point
        generator, scores = random.Random(seed), []
        for _ in range(bootstrap_samples):
            draw = []
            while len(draw) < n:
                left = generator.randrange(n-block_periods+1)
                draw.extend(returns[left:left+block_periods])
            score = sharpe(draw[:n])
            if score is None or not math.isfinite(score):
                result["undefined_bootstrap_samples"] += 1
            else:
                scores.append(score)
        if result["undefined_bootstrap_samples"]:
            result["reason"] = "BOOTSTRAP_UNDEFINED_SAMPLES"
            return result
        scores.sort()
        rank = (bootstrap_samples-1)*.05
        left = math.floor(rank)
        lower = scores[left] + (scores[min(left+1,bootstrap_samples-1)]-scores[left])*(rank-left)
        result.update(status="SUPPLIED_PATH_STATISTICS_ONLY", sharpe_lower_5pct=lower)
        return result
    except (EvidenceError, KeyError, TypeError, ValueError, OverflowError) as error:
        result["reason"] = str(error)
        return result
