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
import re


UNKNOWN = "UNKNOWN"
CAPITAL_BASIS = "ALL_COMMITTED_ACCOUNT_CAPITAL"
LIMITATIONS = (
    "TARGET_VOLATILITY_SCALING_NOT_IMPLEMENTED",
    "OOS_PROTOCOL_AND_SEALED_WINDOW_NOT_VERIFIED",
    "FULL_EXECUTION_COST_AND_EVENT_STREAM_COMPLETENESS_NOT_VERIFIED",
    "SHARPE_LOWER_BOUND_OR_DSR_NOT_IMPLEMENTED",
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
