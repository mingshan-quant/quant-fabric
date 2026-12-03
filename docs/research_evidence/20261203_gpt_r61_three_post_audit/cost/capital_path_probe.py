#!/usr/bin/env python3
"""Frozen-score bridge to the unchanged original Book, plus synthetic counterexamples.

No expression generation, ranking universe change, production access or trading.
The original engine accepts one scalar fee. Per-symbol/time bid/ask costs remain
UNSUPPORTED, and this bridge never calls a commission-only result full cost.
"""
import argparse
import hashlib
import json
from decimal import Decimal
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
PINS = {"alpha_factory.py": "f7b5282f2d44d3e37b25173dedea701d178d9f65",
        "vec_panel_screen.py": "1ff370fb97b4bc137cc091e9cdf829a35ed7e5c2"}


def load_original(repo_root):
    source = Path(repo_root).resolve() / "tools"
    pins = []
    for name, expected in PINS.items():
        raw = (source / name).read_bytes()
        actual = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        if actual != expected:
            raise ValueError("frozen_source_changed:" + name)
        pins.append({"path": str(source / name), "git_blob": actual,
                     "sha256": hashlib.sha256(raw).hexdigest()})
    sys.path.insert(0, str(source))
    import alpha_factory as A
    if Path(A.__file__).resolve() != (source / "alpha_factory.py").resolve():
        raise ValueError("wrong_imported_factory")
    if Path(A.V.__file__).resolve() != (source / "vec_panel_screen.py").resolve():
        raise ValueError("wrong_imported_vector_engine")
    return A, pins


def account_counterexample(A):
    # g is the already aggregated fractional period return accepted by _account.
    # This deliberately isolates the compounding stage, not Book allocation.
    gross, turnover, old_fee, new_fee = map(Decimal, ("0.1", "2.1", "0.0035", "0.001"))
    old_g, new_g = gross - turnover * old_fee, gross - turnover * new_fee
    old_eq = Decimal("100")
    posthoc, details = Decimal(0), []
    for period in range(2):
        old_net, new_fee_same_size = old_eq * old_g, old_eq * new_g
        details.append({"period": period, "old_starting_equity": str(old_eq),
                        "old_gross": str(old_eq * gross), "old_fee": str(old_eq * turnover * old_fee),
                        "new_fee_on_old_size": str(old_eq * turnover * new_fee),
                        "new_net_on_old_size": str(new_fee_same_size)})
        posthoc += new_fee_same_size
        old_eq += old_net
    def original(g):
        return A._account(A.np.array([[float(g), float(g)]]), A.np.zeros((1, 2), int),
                          A.np.full((1, 2), 2), A.np.array([0, 1]), 2, 100.0)
    old_result, new_result = original(old_g), original(new_g)
    actual_new = float(new_result["net"][0])
    assert abs(float(old_result["net"][0]) - float(old_eq - 100)) < 1e-12
    assert abs(float(posthoc) - 20.4870435) < 1e-12
    assert abs(actual_new - 20.538441) < 1e-12
    assert float(posthoc) < 20.51 < actual_new
    return {"scope": "SYNTHETIC_ACCOUNT_STAGE_ONLY", "capital": 100,
            "gross_fraction_each_period": str(gross), "fee_turnover_fraction_each_period": str(turnover),
            "old_35bp_original_account_net": float(old_result["net"][0]),
            "fixed_old_size_reprice_at_10bp": str(posthoc), "new_10bp_original_account_net": actual_new,
            "comparison_candidate_net": 20.51, "ranking_flips": True,
            "second_period_equity_old": "109.26500", "second_period_equity_new": "109.7900",
            "period_trace_fixed_old_size": details}


def replay_book(A, doc):
    if doc.get("schema") != "frozen_score_capital_bridge/v1":
        raise ValueError("bridge_schema")
    # An API marker, not a hidden flattening of heterogeneous costs to a scalar.
    if doc.get("per_symbol_spreads") is not None or doc.get("per_symbol_fee_rates") is not None:
        return {"status": "UNKNOWN_UNSUPPORTED_COST_MATRIX", "net": None,
                "reason": "original_Book_and_ExecutionRisk_accept_scalar_fee_bps_only; no_bid_ask_cost_parameter",
                "commission_only_replay_run": False}
    ms = A.np.array(doc["ms"], dtype=A.np.int64)
    opn = A.np.array(doc["open"], dtype=float)
    ok = A.np.array(doc["eligible"], dtype=bool)
    scores = A.np.array(doc["frozen_scores"], dtype=float)
    known = A.np.array(doc["cost_known"], dtype=bool)
    if opn.shape != ok.shape or opn.shape != known.shape or opn.shape[0] != ms.size:
        raise ValueError("bridge_array_shape")
    funding = [(A.np.array(x[0], dtype=A.np.int64), A.np.array(x[1], dtype=float),
                A.np.array(x[2], dtype=float)) for x in doc["funding"]]
    if len(funding) != opn.shape[1]:
        raise ValueError("funding_symbol_count")
    bad = A._csum((~known).astype(A.np.int64))
    args = {k: doc[k] for k in ("R", "q", "start", "end", "min_n", "capital", "fees", "verified_settlement_marks")}
    rows = A.np.arange(doc["start"], doc["end"] - doc["R"] + 1, doc["R"])
    if scores.shape != (rows.size, opn.shape[1]):
        raise ValueError("frozen_scores_must_match_exact_original_decision_rows_and_symbol_order")
    score_hash_before = hashlib.sha256(scores.tobytes()).hexdigest()
    outputs = []
    masks = []
    for fee in doc["scalar_fee_bps_comparisons"]:
        if isinstance(fee, (list, dict)):
            raise ValueError("scalar_fee_required")
        book = A.Book(ms, opn, ok, funding, bad, fee_bps=float(fee), **args)
        longs, shorts, booked, k = A._books(scores[None], book.ok & A.np.isfinite(scores), doc["q"], doc["min_n"])
        masks.append((longs.tobytes(), shorts.tobytes(), booked.tobytes()))
        result = book.run(scores)
        outputs.append({"fee_bps": float(fee), "allocation": float(book.risk.allocation),
                        "first_period_per_leg_notional": float(doc["capital"] * book.risk.allocation / (2 * k[0])) if k.size else None,
                        "result": A._clean(result)})
    # _clean does not normalize ndarray, so leave array conversion to outer JSON.
    assert all(m == masks[0] for m in masks)
    assert hashlib.sha256(scores.tobytes()).hexdigest() == score_hash_before
    return {"status": "SCALAR_COMMISSION_ONLY_ORIGINAL_BOOK_REPLAY", "symbol_order": doc["symbol_order"],
            "frozen_scores_sha256": score_hash_before, "signals_and_selected_sides_identical": True,
            "expression_generation_calls": 0, "funding_events_reused_unchanged": True,
            "funding_cash_amounts": "recomputed_by_original_engine_on_new_quantities",
            "full_fee_plus_symbol_spread_result": "UNKNOWN; original engine has no bid/ask or per-symbol fee parameter",
            "source_and_input_authenticity": "source blobs verified; frozen input provenance and completeness remain caller-attested",
            "comparisons": outputs}


def fixture():
    H = 3600000
    return {"schema": "frozen_score_capital_bridge/v1", "scope": "SYNTHETIC_ONLY",
            "symbol_order": ["LONG_SYNTHETIC", "SHORT_SYNTHETIC"], "ms": [0, H, 2*H],
            "open": [[100, 100], [110, 90], [121, 81]], "eligible": [[True, True]]*3,
            "cost_known": [[True, True]]*3, "frozen_scores": [[1, -1], [1, -1]],
            "funding": [[[H//2], [0.0001], [105]], [[], [], []]],
            "R": 1, "q": 0.5, "start": 0, "end": 2, "min_n": 2, "capital": 100,
            "fees": "full_rotation", "verified_settlement_marks": True,
            "scalar_fee_bps_comparisons": [35, 10]}


def json_default(x):
    if hasattr(x, "tolist"):
        return x.tolist()
    raise TypeError(type(x).__name__)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", type=Path, required=True,
                        help="frozen engineering checkout; two tools/ source blobs are verified before import")
    parser.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "capital_path_probe_results.json")
    args = parser.parse_args()
    A, pins = load_original(args.repo_root)
    if args.input:
        raw = args.input.read_bytes()
        result = replay_book(A, json.loads(raw))
        result["input_sha256"] = hashlib.sha256(raw).hexdigest()
    else:
        doc = fixture()
        full = replay_book(A, doc)
        turnover = replay_book(A, dict(doc, fees="turnover"))
        rejected = replay_book(A, dict(doc, per_symbol_spreads={"LONG_SYNTHETIC": 2, "SHORT_SYNTHETIC": 5}))
        assert rejected["net"] is None and not rejected["commission_only_replay_run"]
        a, b = full["comparisons"]
        assert a["allocation"] != b["allocation"]
        assert a["first_period_per_leg_notional"] != b["first_period_per_leg_notional"]
        result = {"counterexample": account_counterexample(A), "original_full_rotation_bridge": full,
                  "original_turnover_bridge": turnover, "heterogeneous_cost_rejection": rejected,
                  "checks_passed": 7, "real_strategy_repricing": "NOT_RUN_MISSING_ORIGINAL_ARRAYS"}
        (ROOT / "capital_path_synthetic_input.json").write_text(json.dumps(doc, indent=2) + "\n")
    result["source_pins"] = pins
    result["script_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    args.output.write_text(json.dumps(result, indent=2, default=json_default) + "\n")
    print(json.dumps(result, default=json_default))


if __name__ == "__main__":
    main()
