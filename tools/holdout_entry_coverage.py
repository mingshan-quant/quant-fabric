"""Read a pinned Freqtrade observation before valuing missed-entry costs."""
import argparse
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from producer.backtest_observation import MAX_BYTES, open_observation


_TERMINATIONS = {
    "NATIVE_ENTRY_TIMEOUT", "NATIVE_ENTRY_CANCEL_OR_REPLACE",
    "NATIVE_CANCEL_OPEN_ORDERS", "NATIVE_WINDOW_END_DISCARD",
}
_RECORDS = {"HEADER", "COVERAGE", "POINT", "SIGNAL", "OUTCOME", "NATIVE_TRADE_FINAL", "END"}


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


def check_entry_coverage(path, expected_sha256):
    """Match submitted entry identities with retained fills or dispositions."""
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
                if kind != "HEADER" or row["engine"] != "2026.10" or row["schema_version"] != 1:
                    raise ValueError("invalid native observation header")
                header = row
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
                        continue
                    if row["pair"] != order["pair"]:
                        raise ValueError("entry pair mismatch")
                    key = row["pair"], *identity
                    if key in submitted:
                        raise ValueError("repeated entry creation")
                    submitted[key] = order_sizes(order)[0]
                    entry_trades.add(identity[0])
                if new_ids - captured:
                    counts["unmapped_new_orders"] += len(new_ids - captured)
                if row.get("direction") and not row["entry_events"] and not new_ids:
                    counts["signals_without_entry_call_or_new_order"] += 1
                for event in row["entry_events"]:
                    if event.get("branch") != "ENTRY_CALL_RETURNED" or event.get("trade_id") not in entry_trades:
                        counts["unresolved_entry_calls"] += 1
            if kind == "NATIVE_TRADE_FINAL":
                for order in row["orders"]:
                    if order["ft_is_entry"] is True:
                        if row["pair"] != order["pair"] or order["is_open"] is not False:
                            raise ValueError("invalid final entry order")
                        add_terminal((row["pair"], row["trade_id"], int(order["order_id"])), order)
            for event in row.get("entry_order_terminations", ()):
                order = event["native_order"]
                if (event["reason"] not in _TERMINATIONS or order["ft_is_entry"] is not True
                        or event["pair"] != order["pair"] or event["native_order_id"] != int(order["order_id"])):
                    raise ValueError("invalid entry termination")
                reasons[event["reason"]] += 1
                add_terminal((event["pair"], event["trade_id"], event["native_order_id"]), order)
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
    return {
        "scope": "NATIVE_SIMULATED_SUBMITTED_ENTRY_CENSUS",
        "source_sha256": expected_sha256,
        "window": [header["start"], header["end"]],
        "counts": dict(counts),
        "termination_reasons": dict(reasons),
        "unvalued_base_by_pair": {pair: str(qty) for pair, qty in sorted(remaining.items())},
        "complete_execution_costs": "NOT_ESTABLISHED",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observation", type=Path)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    print(json.dumps(check_entry_coverage(args.observation, args.sha256), sort_keys=True))
