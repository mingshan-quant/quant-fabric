"""Read a pinned Freqtrade observation before valuing missed-entry costs."""
import argparse
from datetime import datetime, timedelta, timezone
from collections import Counter
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from producer.backtest_observation import MAX_BYTES, open_observation
from producer import cost_quote_window_v2 as quotes


_TERMINATIONS = {
    "NATIVE_ENTRY_TIMEOUT", "NATIVE_ENTRY_CANCEL_OR_REPLACE",
    "NATIVE_CANCEL_OPEN_ORDERS", "NATIVE_WINDOW_END_DISCARD",
}
_RECORDS = {"HEADER", "COVERAGE", "POINT", "SIGNAL", "OUTCOME", "NATIVE_TRADE_FINAL", "END"}
_ENGINES = ("2026.10", "2026.11")


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate observation field")
    return result


def invalid_constant(value):
    raise ValueError(f"invalid observation constant: {value}")


def stored_digest(path):
    if path.is_symlink() or not 0 < path.stat().st_size <= MAX_BYTES:
        raise ValueError("invalid observation file")
    digest = sha256()
    with path.open("rb") as stream:
        while block := stream.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def order_sizes(order):
    requested = Decimal(str(order["amount"]))
    filled = Decimal(str(order["filled"]))
    if (not requested.is_finite() or not filled.is_finite()
            or not 0 <= filled <= requested or not requested > 0):
        raise ValueError("invalid entry order quantities")
    return requested, filled


def check_entry_coverage(path, expected_sha256, *, entry=None, engine="2026.10", expected_binding_sha256=None):
    """Match submitted entry identities with retained fills or dispositions."""
    if engine not in _ENGINES:
        raise ValueError("unsupported native observation engine")
    if engine == "2026.11" and expected_binding_sha256 is None:
        raise ValueError("expected frozen observation binding required")
    if expected_binding_sha256 is not None and (
            not isinstance(expected_binding_sha256, str) or not quotes.HEX.fullmatch(expected_binding_sha256)):
        raise ValueError("expected frozen observation binding required")
    path = Path(path)
    if stored_digest(path) != expected_sha256:
        raise ValueError("observation file digest mismatch")
    digest = sha256()
    submitted, terminal = {}, {}
    counts = Counter({key: 0 for key in (
        "fully_filled_entry_orders", "orders_needing_unfilled_reference",
        "signals_without_entry_call_or_new_order", "unmapped_new_orders", "unresolved_entry_calls",
    )})
    reasons, remaining = Counter(), Counter()
    header = footer = None
    records = 0
    detail = None
    previous_fill = None
    binding_pin = window_pin = units = quote_identity = None
    if entry is not None:
        pair, trade_id, order_id = entry
        detail = dict(pair=pair, trade_id=trade_id, order_id=order_id, created_at=None,
                      terminal_at=None, terminal_reason=None, side=None, limit_price=None,
                      requested_quantity=None, filled_quantity=None, remaining_quantity=None, replacement_order_ids=[],
                      native_created_at=None, observation_gap=None)

    def observe_target_order(order, at):
        nonlocal previous_fill
        if detail["observation_gap"]:
            return
        try:
            requested, filled = order_sizes(order)
            native_ms = order.get("order_timestamp")
            if type(native_ms) is not int or native_ms <= 0:
                raise ValueError("native_order_creation_time_unknown")
            born = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=native_ms)
            if not detail["created_at"] or born > quotes.stamp(detail["created_at"]) or born > quotes.stamp(at):
                raise ValueError("native_order_creation_chronology")
            native_at = born.isoformat()
            if detail["native_created_at"] not in (None, native_at):
                raise ValueError("native_order_creation_changed")
            if previous_fill is not None and filled < previous_fill:
                raise ValueError("native_cumulative_fill_regressed")
            if (Decimal(detail["requested_quantity"]) != requested or order.get("ft_order_side") != detail["side"]
                    or order.get("order_type") != "limit" or detail["limit_price"] is None
                    or order.get("price") is None or Decimal(str(order["price"])) != Decimal(detail["limit_price"])):
                raise ValueError("native_entry_terms_changed_or_unavailable")
            previous_fill = filled
            detail["native_created_at"] = native_at
        except (ValueError, TypeError, ArithmeticError) as error:
            detail["observation_gap"] = str(error)

    def add_terminal(key, order):
        sizes = order_sizes(order)
        if key in terminal and terminal[key] != sizes:
            raise ValueError("conflicting terminal entry quantity")
        terminal[key] = sizes

    binding = {"backtest_observation": {"codec": "gzip"}} if path.name.endswith(".gz") else {}
    with open_observation(path, binding) as stream:
        while raw := stream.readline(1024 * 1024 + 1):
            if len(raw) > 1024 * 1024 or not raw.endswith(b"\n") or footer is not None:
                raise ValueError("invalid observation record boundary")
            row = json.loads(raw, parse_float=Decimal, object_pairs_hook=unique_fields,
                             parse_constant=invalid_constant)
            kind = row["kind"]
            if kind not in _RECORDS:
                raise ValueError("invalid native observation record")
            if header is None:
                if kind != "HEADER" or row["engine"] != engine or row["schema_version"] != 1:
                    raise ValueError("invalid native observation header")
                header_binding = row.get("binding", {})
                observer_pin = header_binding.get("backtest_observation") if isinstance(header_binding, dict) else None
                # Already-written .10 streams can omit this optional metadata.
                # .11 always needs its explicit independently pinned engine.
                bound_engine = observer_pin.get("engine", "2026.10") if isinstance(observer_pin, dict) else "2026.10"
                if bound_engine != engine:
                    raise ValueError("native observation engine binding mismatch")
                header = row
                if isinstance(row.get("binding"), dict):
                    binding_pin = sha256(quotes.canonical(json.loads(raw)["binding"])).hexdigest()
                if expected_binding_sha256 is not None and binding_pin != expected_binding_sha256:
                    raise ValueError("frozen observation binding mismatch")
                if entry is not None and binding_pin is not None:
                    window_pin = row["binding"].get("cost_quote_window_sha256")
                    units = row["binding"].get("units")
                    quote_identity = {key: row["binding"].get(key)
                                      for key in ("run_id", "package_sha256", "strategy_class")}
            elif kind == "HEADER":
                raise ValueError("repeated native observation header")
            if kind == "END":
                footer = row
                continue
            digest.update(raw)
            records += 1
            if kind == "OUTCOME":
                new_ids = {tuple(ids) for ids in row["new_order_ids"]}
                if len(new_ids) != len(row["new_order_ids"]):
                    raise ValueError("repeated new order identity")
                captured = set()
                entry_trades = set()
                for change in row["changed_orders"]:
                    order = change["native_order"]
                    identity = change["trade_id"], int(order["order_id"])
                    captured.add(identity)
                    if identity not in new_ids or order["ft_is_entry"] is not True:
                        if entry == (row["pair"], *identity):
                            observe_target_order(order, row.get("at"))
                        continue
                    if row["pair"] != order["pair"]:
                        raise ValueError("entry pair mismatch")
                    key = row["pair"], *identity
                    if key in submitted:
                        raise ValueError("repeated entry creation")
                    submitted[key] = order_sizes(order)[0]
                    entry_trades.add(identity[0])
                    if key == entry:
                        detail.update(created_at=row.get("at"), side=order.get("ft_order_side"),
                                      limit_price=str(order["price"]) if order.get("order_type") == "limit"
                                      and order.get("price") is not None else None,
                                      requested_quantity=str(submitted[key]))
                        observe_target_order(order, row.get("at"))
                if new_ids - captured:
                    counts["unmapped_new_orders"] += len(new_ids - captured)
                events = row.get("entry_events")
                if events is None:
                    counts["outcomes_missing_entry_events"] += 1
                elif row.get("direction") and not events and not new_ids:
                    counts["signals_without_entry_call_or_new_order"] += 1
                for event in events or ():
                    if event.get("branch") != "ENTRY_CALL_RETURNED" or event.get("trade_id") not in entry_trades:
                        counts["unresolved_entry_calls"] += 1
            if kind == "NATIVE_TRADE_FINAL":
                for order in row["orders"]:
                    if order["ft_is_entry"] is True:
                        if row["pair"] != order["pair"] or order["is_open"] is not False:
                            raise ValueError("invalid final entry order")
                        key = row["pair"], row["trade_id"], int(order["order_id"])
                        add_terminal(key, order)
                        filled_ms = order.get("order_filled_timestamp")
                        requested, filled = terminal[key]
                        if key == entry and filled == requested and type(filled_ms) is int:
                            detail.update(terminal_reason="NATIVE_ENTRY_FILLED", terminal_at=(
                                datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=filled_ms)
                            ).isoformat())
                            observe_target_order(order, detail["terminal_at"])
            for event in row.get("entry_order_terminations", ()):
                order = event["native_order"]
                if (event["reason"] not in _TERMINATIONS or order["ft_is_entry"] is not True
                        or event["pair"] != order["pair"] or event["native_order_id"] != int(order["order_id"])):
                    raise ValueError("invalid entry termination")
                reasons[event["reason"]] += 1
                key = event["pair"], event["trade_id"], event["native_order_id"]
                add_terminal(key, order)
                if key == entry:
                    at, reason = event.get("at"), event["reason"]
                    observe_target_order(order, at)
                    successors = event.get("replacement_native_order_ids", [])
                    if detail["terminal_reason"] is not None and (
                            detail["terminal_at"], detail["terminal_reason"], detail["replacement_order_ids"]
                    ) != (at, reason, successors):
                        raise ValueError("conflicting native entry dispositions")
                    detail.update(terminal_at=at, terminal_reason=reason, replacement_order_ids=successors)
    if (footer is None or footer["records"] != records or footer["sha256"] != digest.hexdigest()
            or stored_digest(path) != expected_sha256):
        raise ValueError("observation stream integrity failed")

    counts["submitted_entry_orders"] = len(submitted)
    counts["unobserved_terminations"] = len(submitted.keys() - terminal.keys())
    counts["terminal_without_creation"] = len(terminal.keys() - submitted.keys())
    for key in submitted.keys() & terminal.keys():
        requested, filled = terminal[key]
        if requested != submitted[key]:
            raise ValueError("changed entry quantity for the same order")
        if requested == filled:
            counts["fully_filled_entry_orders"] += 1
        else:
            counts["orders_needing_unfilled_reference"] += 1
            remaining[key[0]] += requested - filled
    if entry in submitted and entry in terminal and not detail["observation_gap"]:
        requested, filled = terminal[entry]
        detail.update(filled_quantity=str(filled), remaining_quantity=str(requested - filled))
    return {
        **({"entry": detail, "cost_quote_window_sha256": window_pin,
            "quote_identity": quote_identity, "units": units}
           if detail is not None else {}),
        "scope": "NATIVE_SIMULATED_SUBMITTED_ENTRY_CENSUS",
        "engine": engine,
        "binding_sha256": binding_pin,
        "source_sha256": expected_sha256,
        "window": [header["start"], header["end"]],
        "counts": dict(counts),
        "termination_reasons": dict(reasons),
        "unvalued_base_by_pair": {pair: str(qty) for pair, qty in sorted(remaining.items())},
        "complete_execution_costs": "NOT_ESTABLISHED",
    }


def estimate_unfilled_repricing(report, *, expected_binding_sha256, window, sample, raw):
    """Price one native limit remainder against one supplied causal top-of-book snapshot.

    This signed replacement-price comparison does not establish a fill, strategy P&L
    or an additive cost across orders replacing the same exposure.
    """
    result = dict(state="UNKNOWN", signed_usdt=None, scope="ONE_SIMULATED_ENTRY_LIMIT_TO_DISPLAYED_QUOTE",
                  source_sha256=report["source_sha256"], entry=report.get("entry"))
    try:
        entry = report["entry"]
        if (not isinstance(expected_binding_sha256, str) or not quotes.HEX.fullmatch(expected_binding_sha256)
                or expected_binding_sha256 != report["binding_sha256"]
                or window["policy_sha256"] != report["cost_quote_window_sha256"]
                or report.get("quote_identity") != {key: window["body"][key]
                    for key in ("run_id", "package_sha256", "strategy_class")}):
            raise ValueError("observation_and_frozen_quote_window_mismatch")
        rebuilt = quotes.capture_existing_response(raw=raw, window=window,
            request_started_at=sample["body"]["request_started_at"], received_at=sample["body"]["received_at"])
        if rebuilt != sample or entry["pair"] != rebuilt["body"]["pair"]:
            raise ValueError("quote_original_or_market_mismatch")
        if entry["observation_gap"]:
            raise ValueError(entry["observation_gap"])
        if (entry["terminal_reason"] not in _TERMINATIONS | {"NATIVE_ENTRY_FILLED"}
                or entry["side"] not in ("buy", "sell") or entry["created_at"] is None or entry["terminal_at"] is None):
            raise ValueError("native_limit_entry_or_disposition_unknown")
        terminal = quotes.stamp(entry["terminal_at"])
        created = quotes.stamp(entry["native_created_at"])
        observation_start, observation_end = map(quotes.stamp, report["window"])
        policy, quote = window["body"], rebuilt["body"]
        if not (observation_start <= created <= quotes.stamp(entry["created_at"]) <= terminal <= observation_end
                and quotes.stamp(policy["starts_at"]) <= created <= terminal < quotes.stamp(policy["ends_at"])):
            raise ValueError("order_outside_reference_window")
        if entry["terminal_reason"] == "NATIVE_ENTRY_FILLED":
            return dict(result, state="NOT_APPLICABLE", reason="entry_already_fully_filled")
        age = terminal - quotes.stamp(quote["exchange_at"])
        if not (quotes.stamp(quote["received_at"]) <= terminal
                and timedelta(0) <= age <= timedelta(milliseconds=policy["max_pre_fill_age_ms"])):
            raise ValueError("no_timely_quote_at_disposition")
        if report.get("units") != {"amount_unit": "BASE", "price_unit": "QUOTE_PER_BASE", "quote_currency": "USDT"}:
            raise ValueError("order_and_book_base_quantity_units_unverified")
        remaining = quotes.number(entry["remaining_quantity"], positive=True)
        limit = quotes.number(entry["limit_price"], positive=True)
        buy = entry["side"] == "buy"
        book = json.loads(raw)
        if quotes.number(book.get("askQty" if buy else "bidQty")) < remaining:
            raise ValueError("displayed_side_has_insufficient_quantity")
        price = quotes.number(quote["ask" if buy else "bid"], positive=True)
        with localcontext() as context:
            context.prec = 160
            difference = (price - limit if buy else limit - price) * remaining
        return dict(result, state="ESTIMATED", signed_usdt=format(difference, "f"),
                    original_quote_sha256=quote["raw_sha256"], price_usdt_per_base=str(price),
                    policy_sha256=window["policy_sha256"])
    except (KeyError, TypeError, ValueError) as error:
        return dict(result, reason=str(error))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observation", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--engine", choices=_ENGINES, default="2026.10",
                        help="engine from the independent frozen plan")
    parser.add_argument("--entry", nargs=3, metavar=("PAIR", "TRADE_ID", "ORDER_ID"),
                        help="inspect a single submitted native entry and its observed terminal remainder")
    parser.add_argument("--quote-reference", type=Path,
                        help="JSON with a previously frozen window and its captured sample metadata")
    parser.add_argument("--raw-quote", type=Path, help="original bookTicker response paired with the sample")
    parser.add_argument("--binding-sha256", help="expected simulation binding from the independent frozen plan")
    args = parser.parse_args()
    reference_options = (args.quote_reference, args.raw_quote)
    if any(reference_options) and not (args.entry and all(reference_options) and args.binding_sha256):
        parser.error("pricing a remainder requires --entry, --quote-reference, --raw-quote and --binding-sha256")
    entry = (args.entry[0], int(args.entry[1]), int(args.entry[2])) if args.entry else None
    report = check_entry_coverage(args.observation, args.sha256, entry=entry,
                                  engine=args.engine, expected_binding_sha256=args.binding_sha256)
    if args.quote_reference:
        try:
            with args.quote_reference.open("rb") as stream:
                data = stream.read(quotes.MAX_RAW + 1)
            if len(data) > quotes.MAX_RAW:
                raise ValueError("reference_metadata_too_large")
            reference = json.loads(data, object_pairs_hook=unique_fields, parse_constant=invalid_constant)
            with args.raw_quote.open("rb") as stream:
                raw = stream.read(quotes.MAX_RAW + 1)
            report["repricing"] = estimate_unfilled_repricing(report, expected_binding_sha256=args.binding_sha256,
                window=reference["window"], sample=reference["sample"], raw=raw)
        except (OSError, KeyError, TypeError, ValueError) as error:
            report["repricing"] = dict(state="UNKNOWN", signed_usdt=None, reason=str(error))
    print(json.dumps(report, sort_keys=True))
