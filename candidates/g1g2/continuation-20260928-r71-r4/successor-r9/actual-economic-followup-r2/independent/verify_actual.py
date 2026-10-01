"""Read-only, sample-specific arithmetic and static-source review; no backtest/API."""
import argparse
import ast
from collections import Counter
import csv
from decimal import Decimal, localcontext
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import tarfile
import zipfile


ARCHIVE_SHA = "2415c94cc1d65c36168477e67e28297bdc29276ef2de4b44def51c4bf81a8489"
CAPSULE_SHA = "d97649006083786a13f5a5cec52b6d078cb1cfcbff00149c49a87c47032349e2"
STRATEGY_SHA = "1e1bc16f184983b2b2e3df6192541acdcc17887f9c4b1599297ecde18398d34a"
STRATEGY = "QFDevelopmentd94ef468455fb9ab64cb769a"
PROGRAM = "economic-loop-c01-finite-governed-successor-08-run-01"
TOLERANCE = Decimal("0.0000001")
STAKE_HALF_QUANTUM = Decimal("0.000000005")
ZERO = Decimal("0")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def dec(value):
    require(not isinstance(value, bool) and value is not None, "not numeric")
    result = Decimal(str(value))
    require(result.is_finite(), "non-finite number")
    return result


def calculate(trade, contract):
    """Base-currency amount already embodies exposure; never multiply by leverage."""
    with localcontext() as ctx:
        ctx.prec = 60
        require(trade["is_short"] is False and trade["is_open"] is False,
                "review supports only this sample's closed long trades")
        require(trade["pair"] == "BTC/USDT:USDT", "unexpected pair")
        amount, op, cl = (dec(trade[k]) for k in ("amount", "open_rate", "close_rate"))
        leverage = dec(trade["leverage"])
        require(min(amount, op, cl, leverage) > 0, "invalid exposure")
        open_n, close_n = amount * op, amount * cl
        require(abs(open_n - dec(trade["stake_amount"]) * leverage)
                <= STAKE_HALF_QUANTUM * leverage, "stake/notional mismatch")
        require(dec(trade["fee_open"]) == dec(trade["fee_close"])
                == dec(contract["fee_rate_per_leg"]), "fee contract mismatch")
        orders = trade["orders"]
        require(len(orders) == 2, "single entry/exit required")
        entries = [x for x in orders if x["ft_is_entry"] is True]
        exits = [x for x in orders if x["ft_is_entry"] is False]
        require(len(entries) == len(exits) == 1, "order role mismatch")
        for order, rate, side, ts in (
            (entries[0], op, "buy", trade["open_timestamp"]),
            (exits[0], cl, "sell", trade["close_timestamp"]),
        ):
            require(dec(order["amount"]) == amount and dec(order["safe_price"]) == rate
                    and order["ft_order_side"] == side
                    and order["order_filled_timestamp"] == ts, "order/trade mismatch")
        gross = close_n - open_n
        fee_open = open_n * dec(trade["fee_open"])
        fee_close = close_n * dec(trade["fee_close"])
        funding = dec(trade["funding_fees"])
        net = gross - fee_open - fee_close + funding
        native = dec(trade["profit_abs"])
        delta = net - native
        require(abs(delta) <= TOLERANCE, "native profit mismatch")
        base_open = open_n * dec(contract["slippage"]["open_rate"])
        base_close = close_n * dec(contract["slippage"]["close_rate"])
        stress = contract["preregistered_stress"]
        require(dec(stress["additional_fee_rate"]) == ZERO
                and dec(stress["adverse_funding_rate_once"]) == ZERO,
                "review does not invent other stress costs")
        stress_open = open_n * dec(stress["open_slippage_rate"])
        stress_close = close_n * dec(stress["close_slippage_rate"])
        return dict(open_notional=open_n, close_notional=close_n,
                    gross_price_pnl=gross, fee_open=fee_open, fee_close=fee_close,
                    funding_cashflow=funding, reconstructed_net_profit=net,
                    native_profit_abs=native, native_reconciliation_delta=delta,
                    slippage_open=base_open, slippage_close=base_close,
                    net_after_slippage=native - base_open - base_close,
                    stress_slippage_open=stress_open, stress_slippage_close=stress_close,
                    stress_additional_fee=ZERO, stress_adverse_funding=ZERO,
                    stress_net=native - stress_open - stress_close)


def reconcile(trades, contract, cashflow):
    require(len(trades) == len(cashflow["trades"]) == 846, "846 trades required")
    require(len(cashflow["transactions"]) == 4230, "4230 transactions required")
    require(cashflow["contract"] == contract, "worker/task cost contract mismatch")
    require(dec(cashflow["native_profit_abs_tolerance"]) == TOLERANCE,
            "unexpected native tolerance")
    indexed = {x["trade_index"]: x for x in cashflow["trades"]}
    require(len(indexed) == 846 and set(indexed) == set(range(846)), "trade index bijection")
    txs = {(x["trade_index"], x["kind"]): x for x in cashflow["transactions"]}
    require(len(txs) == 4230, "duplicate transaction")
    rows = []
    with localcontext() as ctx:
        ctx.prec = 60
        for i, trade in enumerate(trades):
            computed = calculate(trade, contract)
            reported = indexed[i]
            require(all(reported[k] == trade[k] for k in
                        ("pair", "open_timestamp", "close_timestamp")), "row identity mismatch")
            require(reported["direction"] == "long", "row direction mismatch")
            for key, value in computed.items():
                require(dec(reported[key]) == value, f"cashflow field mismatch: {i}/{key}")
            for kind, value, timestamp in (
                ("open_price", -computed["open_notional"], trade["open_timestamp"]),
                ("open_fee", -computed["fee_open"], trade["open_timestamp"]),
                ("close_price", computed["close_notional"], trade["close_timestamp"]),
                ("close_fee", -computed["fee_close"], trade["close_timestamp"]),
                ("funding_aggregate", computed["funding_cashflow"], None),
            ):
                tx = txs[(i, kind)]
                require(dec(tx["cashflow"]) == value and tx["timestamp"] == timestamp
                        and tx["currency"] == "USDT", f"transaction mismatch: {i}/{kind}")
            rows.append(dict(trade_index=i, open_timestamp=trade["open_timestamp"],
                             close_timestamp=trade["close_timestamp"], **computed))
        totals = {k: sum((r[k] for r in rows), ZERO) for k in computed}
        aliases = {"price_pnl": "gross_price_pnl", "funding_pnl": "funding_cashflow"}
        for key, value in cashflow["totals"].items():
            if key == "fees":
                total = totals["fee_open"] + totals["fee_close"]
            elif key == "slippage_cost":
                total = totals["slippage_open"] + totals["slippage_close"]
            else:
                total = totals[aliases.get(key, key)]
            require(dec(value) == total, f"cashflow total mismatch: {key}")
    return rows, totals


def extract_dsl(source):
    tree = ast.parse(source)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == STRATEGY)
    assignment = next(n for n in cls.body if isinstance(n, ast.Assign)
                      and any(isinstance(t, ast.Name) and t.id == "DSL_CONTRACT" for t in n.targets))
    return json.loads(ast.literal_eval(assignment.value.args[0]))


def dependencies(dsl):
    """Bounded grammar only; unknown operators fail instead of claiming non-use."""
    resolved = {}
    for feature in dsl["features"]:
        source = feature["source"]
        if source["kind"] == "feature":
            inputs = set(resolved[source["feature"]])
        elif source["kind"] in ("candle", "informative"):
            inputs = {source["column"]}
        else:
            raise ValueError("unreviewed source kind")
        for transform in feature["transforms"]:
            require(transform["op"] in ("pct_change", "rolling_mean"), "unreviewed transform")
        resolved[feature["name"]] = inputs

    def leaves(node):
        if node is None:
            return set()
        if node["op"] in ("all", "any"):
            return set().union(*(leaves(child) for child in node["args"]))
        require(node["op"] in ("gt", "lt", "is_finite"), "unreviewed condition")
        return resolved[node["feature"]]

    return {name: sorted(leaves(node)) for name, node in dsl["signals"].items()}


def verify(root, archive):
    require(sha(archive.read_bytes()) == ARCHIVE_SHA, "archive pin mismatch")
    file_pins = {}
    with tarfile.open(archive) as tar:
        members = tar.getmembers()
        require(len(members) == 37, "archive count mismatch")
        for member in members:
            name = PurePosixPath(member.name)
            require(member.isfile() and not name.is_absolute() and ".." not in name.parts,
                    "unsafe archive member")
            require(member.name not in file_pins, "duplicate archive path")
            path = root / member.name
            require(path.resolve().is_relative_to(root.resolve()) and not path.is_symlink(),
                    "unsafe mirror path")
            # Hash custody only: Main's arithmetic is never parsed or used as an algorithm.
            data = tar.extractfile(member).read()
            require(data == path.read_bytes(), f"mirror mismatch: {member.name}")
            file_pins[member.name] = {"sha256": sha(data), "bytes": len(data)}
    require({str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}
            == set(file_pins), "mirror extra/missing files")
    program = root / "11_packages/research_programs" / PROGRAM
    task = json.loads((program / "trial.task.json").read_text())
    material = json.loads((program / (PROGRAM + "-trial.contract.json")).read_text())
    worker_path, = (root / "03_evidence/inbox").glob("*.json")
    worker = json.loads(worker_path.read_text())
    cashflow = worker["structured_backtest_result"]["trade_cashflow_evidence"]
    capsule_path, = (root / "03_evidence/inbox").glob("*.zip")
    require(sha(capsule_path.read_bytes()) == CAPSULE_SHA, "capsule pin mismatch")
    with zipfile.ZipFile(capsule_path) as capsule:
        require(sorted(capsule.namelist()) == sorted([
            "source.json", "stats.json", "strategy.py", "export_metadata.json", "runtime_audit.json"
        ]), "capsule member mismatch")
        source = json.loads(capsule.read("source.json"))
        for name, pin in source["files"].items():
            data = capsule.read(name)
            require(len(data) == pin["bytes"] and sha(data) == pin["sha256"], "capsule source pin")
        strategy_bytes = capsule.read("strategy.py")
        stats = json.loads(capsule.read("stats.json"))["strategy"][STRATEGY]
    require(sha(strategy_bytes) == STRATEGY_SHA == material["artifact_sha256"], "strategy pin")
    require(strategy_bytes == (program / (STRATEGY + ".py")).read_bytes(), "strategy mirror")
    dsl = extract_dsl(strategy_bytes)
    require(dsl == material["execution_contract"], "material/source DSL mismatch")
    require(sha(json.dumps(dsl, sort_keys=True, separators=(",", ":")).encode())
            == material["dsl_contract_sha256"], "DSL hash mismatch")
    signal_inputs = dependencies(dsl)
    require(signal_inputs == {"enter_long": ["close"], "exit_long": ["close"],
                              "enter_short": [], "exit_short": []}, "signal dependencies changed")
    require(material["sample_class"] == "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS", "sample class")
    require(worker["task_id"] == task["task_id"] == PROGRAM + "-trial-001", "task binding")
    require(stats["total_trades"] == 846 and stats["trade_count_long"] == 846
            and stats["trade_count_short"] == 0, "native trade counts")
    contract = task["params"]["cashflow_evidence_contract"]
    rows, totals = reconcile(stats["trades"], contract, cashflow)
    with localcontext() as ctx:
        ctx.prec = 60
        aggregate_delta = totals["native_profit_abs"] - dec(stats["profit_total_abs"])
        balance_delta = dec(stats["final_balance"]) - dec(stats["starting_balance"]) - totals["native_profit_abs"]
        require(abs(aggregate_delta) <= TOLERANCE and abs(balance_delta) <= TOLERANCE, "native aggregate")
        max_delta = max(abs(row["native_reconciliation_delta"]) for row in rows)
        worst_indices = [r["trade_index"] for r in rows if abs(r["native_reconciliation_delta"]) == max_delta]
    return {
        "status": "SCOPED_ARITHMETIC_AND_SOURCE_CHECKS_PASS_NOT_FORMAL_ACCEPTANCE",
        "classification": material["sample_class"],
        "scope": "existing native export only; no Freqtrade/economic rerun, OOS, APIs, signing or production writes",
        "archive": {"sha256": ARCHIVE_SHA, "bytes": archive.stat().st_size,
                    "members": 37, "mirror_byte_equal": True},
        "capsule_sha256": CAPSULE_SHA, "source_files": source["files"],
        "input_file_pins": file_pins,
        "main_arithmetic": "byte custody hash only; not parsed, consulted or used as algorithm",
        "arithmetic": {
            "method": "Decimal(str(value)); precision 60; amount*(close-open)-actual-leg-fees+signed funding",
            "cost_parameters": contract, "trades_checked": len(rows), "transactions_checked": 4230,
            "worker_fields_and_totals_equal": True, "totals_usdt": totals,
            "native_profit_abs_tolerance": TOLERANCE, "max_absolute_trade_residual": max_delta,
            "max_residual_trade_indices": worst_indices, "native_sum_minus_export_total": aggregate_delta,
            "balance_change_minus_native_sum": balance_delta,
            "funding_sign_counts": dict(Counter("positive" if dec(t["funding_fees"]) > 0 else
                                                 "negative" if dec(t["funding_fees"]) < 0 else "zero"
                                                 for t in stats["trades"])),
            "slippage_basis": "assumed adverse leg notionals; native rounded profit is baseline; stress replaces baseline, not added twice",
        },
        "strategy": {"sha256": STRATEGY_SHA, "signal_inputs": signal_inputs,
                     "additional_signal_gate": "volume > 0 (source lines 152,164)",
                     "path": "close.shift(1).pct_change(1,fill_method=None) -> ret1 -> rolling(8,min_periods=8).mean().shift(1) -> mom8",
                     "mark_close": "declared informative; no feature or strategy-signal consumption in this exact pinned source",
                     "scope_limit": "not a proof that Freqtrade loading/merge/funding/liquidation never uses mark data"},
        "limitations": [
            "Existing exposed development sample, not independent OOS, mechanism independence or live profitability.",
            "Signed native funding aggregate reconciled; settlement history and dataset completeness not independently re-derived.",
            "Filtered source capsule matched; worker-observed original native ZIP not supplied or recomputed.",
            "No canonical ledger, consumed slot, authority, current runtime or account qualification.",
            "No significance, opposite-signal or unconditional-return control computed.",
        ],
    }, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    require(args.output_dir.resolve() == Path(__file__).resolve().parent, "output outside exclusive directory")
    report, rows = verify(args.root, args.archive)
    csv_buffer = io.StringIO(newline="")
    writer = csv.DictWriter(csv_buffer, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    csv_bytes = csv_buffer.getvalue().encode()
    report["per_trade_recheck"] = {"path": "per-trade-recheck.csv", "rows": len(rows),
                                  "sha256": sha(csv_bytes), "bytes": len(csv_bytes)}
    report["verifier_sha256"] = sha(Path(__file__).read_bytes())
    (args.output_dir / "per-trade-recheck.csv").write_bytes(csv_bytes)
    (args.output_dir / "verification.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n")
    print(json.dumps({"status": report["status"], "trades": len(rows),
                      "totals_usdt": report["arithmetic"]["totals_usdt"],
                      "max_residual": report["arithmetic"]["max_absolute_trade_residual"]}, default=str))


if __name__ == "__main__":
    main()
