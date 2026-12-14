"""Shadow promotion verdicts for fine-analysis requests (#1239 item 1, report only).

Reads every freeze/fine-analysis-requests/<terminal>.json under a research root and
applies promotion-criteria-v1 (core/producer/promotion_criteria_v1.py) to what the
request already holds: trade count and double-fee historical profit. Lookahead,
recursive and out-of-sample checks stay as the request records them; drawdown is
checked only when --wallet and --max-drawdown-limit are given. A verdict is:

- REJECT: a known criterion fails (too few trades, net not positive, drawdown);
- PENDING: every known criterion holds and some input is still not executed;
- PROMOTE: every criterion is known and holds.

Nothing is written. The request's own economic_qualification is not changed and
this report is not a qualification (constitution 15).
"""
import argparse
from collections import Counter
from decimal import Decimal, InvalidOperation
import importlib.util
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parents[1]
CRITERIA = ("core/producer/promotion_criteria_v1.py", "qf/research/promotion_criteria_v1.py")
SCHEMA = "qf.fine-analysis-request.v1"
MAX_BYTES = 50_000
# promotion_criteria_v1.decide reasons that mean "input not executed", not a failure.
NOT_RUN = {"lookahead not cleared", "out-of-sample sign not consistent"}


def criteria():
    for rel in CRITERIA:
        path = HERE / rel
        if path.is_file():
            spec = importlib.util.spec_from_file_location("promotion_criteria_v1", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise FileNotFoundError("promotion_criteria_v1")


def _number(value):
    if isinstance(value, bool):
        raise ValueError("number")
    try:
        out = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("number") from exc
    if not out.is_finite():
        raise ValueError("number")
    return out


def verdict(request, C, *, minimum_trades, wallet=None, limit=None):
    """One row; raises ValueError for a request this report cannot read."""
    if request.get("schema") != SCHEMA or request.get("fee_multiplier") != 2:
        raise ValueError("request_schema")
    trades = request["trades"]
    if type(trades) is not int or trades < 0:
        raise ValueError("request_trades")
    net = _number(request["historical_profit"])
    drawdown = _number(request["historical_drawdown"])
    unknown = []
    if wallet is not None and limit is not None:
        fraction = min(abs(drawdown) / wallet, Decimal(1))
    else:
        fraction, limit = Decimal(0), Decimal(1)
        unknown.append("drawdown")
    lookahead = request.get("lookahead") == "PASS" and request.get("recursive") == "PASS"
    if not lookahead:
        unknown.append("lookahead")
    # No request carries an out-of-sample sign yet; decide() reports it as not consistent.
    unknown.append("out_of_sample")
    _, reasons, version = C.decide(
        trades=trades, net_after_costs=net, max_drawdown=fraction, oos_sign_consistent=None,
        lookahead_free=lookahead, minimum_trades=minimum_trades, max_drawdown_limit=limit)
    failed = [r for r in reasons if r not in NOT_RUN]
    state = "REJECT" if failed else ("PENDING" if unknown else "PROMOTE")
    return dict(terminal_record_id=request.get("terminal_record_id"), experiment_id=request.get("experiment_id"),
                verdict=state, failed=failed, not_executed=unknown, trades=trades,
                historical_profit=format(net, "f"), criteria=version)


def report(root, *, minimum_trades, wallet=None, limit=None):
    C = criteria()
    if type(minimum_trades) is not int or not C.MIN_TRADES_FLOOR <= minimum_trades <= C.MIN_TRADES_CEILING:
        raise ValueError("minimum_trades outside the criteria bounds")
    if wallet is not None and not wallet > 0:
        raise ValueError("wallet must be positive")
    rows, unreadable = [], []
    folder = Path(root) / "freeze" / "fine-analysis-requests"
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else ():
        if not re.fullmatch(r"[0-9a-f]{64}\.json", path.name):
            continue
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
                raise ValueError("request_file")
            request = json.loads(path.read_bytes(), parse_float=Decimal)
            if type(request) is not dict or request.get("terminal_record_id") != path.stem:
                raise ValueError("request_name")
            rows.append(verdict(request, C, minimum_trades=minimum_trades, wallet=wallet, limit=limit))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            unreadable.append(dict(file=path.name, reason=str(exc) or type(exc).__name__))
    return dict(
        schema="qf.promotion-shadow.v1", minimum_trades=minimum_trades,
        requests=len(rows), verdicts=dict(Counter(r["verdict"] for r in rows)),
        failed=dict(Counter(f for r in rows for f in (r["failed"] or []))),
        not_executed=dict(Counter(u for r in rows for u in r["not_executed"])),
        rows=rows, unreadable=unreadable)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", required=True, help="research root holding freeze/fine-analysis-requests")
    parser.add_argument("--minimum-trades", type=int, default=30)
    parser.add_argument("--wallet", type=Decimal, help="starting balance the drawdown is measured against")
    parser.add_argument("--max-drawdown-limit", type=Decimal, help="fraction in (0, 1]")
    args = parser.parse_args(argv)
    if (args.wallet is None) != (args.max_drawdown_limit is None):
        parser.error("--wallet and --max-drawdown-limit go together")
    try:
        result = report(args.root, minimum_trades=args.minimum_trades,
                        wallet=args.wallet, limit=args.max_drawdown_limit)
    except (ValueError, FileNotFoundError) as exc:
        print("promotion_shadow_input_error: " + str(exc), file=sys.stderr)
        return 2
    json.dump(result, sys.stdout, ensure_ascii=False, indent=1)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
