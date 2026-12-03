"""Replay frozen baseline equality and synthetic throughput; no market profit claim."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import time

import numpy as np


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    out = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(out)
    return out


def pin(name):
    return hashlib.sha256(name.encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline-root", "--base-root", dest="baseline_root", type=Path, required=True)
    parser.add_argument("--source-root", "--candidate-root", dest="source_root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.source_root.resolve()
    sys.path.insert(0, str(root))
    old_path, new_path = args.baseline_root / "tools/vec_panel_screen.py", root / "tools/vec_panel_screen.py"
    old, new = module("baseline_panel", old_path), module("candidate_panel", new_path)
    F = module("development_funnel", root / "core/producer/development_funnel.py")
    rng = np.random.default_rng(58)
    T, N, H = 721, 30, new.HOUR
    ms = np.arange(T, dtype=np.int64) * H
    opn = 100 * np.exp(np.cumsum(rng.normal(0, .002, (T, N)), axis=0))
    close, qvol = opn.copy(), np.ones_like(opn)
    sig, ok = rng.normal(size=(T, N)), np.ones_like(opn, dtype=bool)
    stamps = np.arange(8, T, 8) * H
    funding = [(stamps, rng.normal(.00005, .00002, len(stamps)), opn[stamps // H, j]) for j in range(N)]
    common = dict(kind="mom", L=1, skip=0, R=24, q=.2, start=24, end=720, capital=1000., fee_bps=10.,
                  min_n=6, sig=sig, ok=ok, cost_known=ok, verified_settlement_marks=True)
    checks = []
    for i in range(16):
        kw = dict(common, R=(12, 24, 48, 168)[i % 4], fee_bps=(0., 5., 15., 30.)[i // 4])
        for fee_model in (old.FULL_ROTATION, old.TURNOVER):
            before_stats, after_stats = {}, {}
            before = old.run(ms, opn, close, qvol, funding, **kw, fees=fee_model, stats=before_stats)
            after = new.run(ms, opn, close, qvol, funding, **kw, fees=fee_model, stats=after_stats)
            assert before == after and before_stats == after_stats, (i, fee_model, before, after)
            checks.append(dict(case=i, fees=fee_model, default_output_and_stats="EXACT_MATCH"))
    score_rows = []
    for family_index in range(50):
        family = "family_" + str(family_index)
        rows = [dict(id=pin(family + ":" + str(i)), expr="synthetic_" + str(i), family=family,
                     rebalance=24, quantile=.2, status="COMPLETE", redundancy="NEW", net_usdt=float(i % 97))
                for i in range(5156 if family_index < 49 else 5114)]  # total 257,758
        spec = dict(capital=1000., window=["2025-01-01", "2025-04-01"], pool=["A", "B"])
        receipt = dict(block_id=pin(family), spec=spec, input_fingerprint=pin("input"), status="DONE",
                       output=dict(rows=rows, families=[dict(family=family, best=dict(id=rows[0]["id"]),
                           p=.5, survives_fdr=False)], draws=99), effective_ids=[])
        raw = json.dumps(receipt, separators=(",", ":")).encode()
        line = {key: receipt[key] for key in ("block_id", "spec", "input_fingerprint", "status")}
        line.update(receipt_sha256=hashlib.sha256(raw).hexdigest(), finished_utc="2026-12-03T00:00:00Z")
        score_rows.append((line, raw))
    clock = time.perf_counter()
    selection = F.select_for_fine(score_rows, per_family_k=4)
    selection_seconds = time.perf_counter() - clock
    assert selection["counts"]["observed_coordinates"] == 257758
    assert len(selection["current"]) == 200
    def filters_at(symbol, at):
        return dict(source_sha256=pin("synthetic-filter"), valid_from_ms=0, valid_until_ms=1000 * H,
                    step_size="0.000001", min_qty="0.000001", min_notional="5")
    values = []
    for _ in range(16):
        values.append(F.middle_screen(ms, opn, close, qvol, funding, symbols=["C" + str(j) for j in range(N)],
            signal=sig, available=ok, start=24, end=720, rebalance=24, quantile=.2, capital=1000.,
            fee_bps=5., min_n=6, cost_known=ok, verified_settlement_marks=True,
            filters_at=filters_at, fee_source=dict(sha256=pin("synthetic-quote"))))
    elapsed = [value["wall_seconds"] for value in values]
    out = dict(scope="SYNTHETIC_CLOUD_MICROBENCHMARK_NOT_MINI_THROUGHPUT_OR_PROFIT",
        sources={"baseline_panel_sha256": hashlib.sha256(old_path.read_bytes()).hexdigest(),
                 "candidate_panel_sha256": hashlib.sha256(new_path.read_bytes()).hexdigest(),
                 "funnel_sha256": hashlib.sha256((root / "core/producer/development_funnel.py").read_bytes()).hexdigest()},
        baseline_equivalence=dict(passed=len(checks), checks=checks),
        selection=dict(original_coordinates=257758, families=50, per_dispatch_k=4, selected=200,
                       remaining=selection["remaining"], wall_seconds=selection_seconds,
                       synthetic_nulls="MISSING_EXPLICITLY_UNKNOWN_NO_DEV_GATE"),
        middle=dict(runs=len(values), symbols=N, input_hours=T, decision_periods=29,
                    mean_seconds=sum(elapsed) / len(elapsed), max_seconds=max(elapsed),
                    first=values[0], excludes="data_loading_and_signal_construction"))
    args.output.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"baseline_cases":len(checks), "selected":200, "selection_seconds":selection_seconds,
                      "middle_mean_seconds":sum(elapsed)/len(elapsed), "middle_max_seconds":max(elapsed)}))


if __name__ == "__main__":
    main()
