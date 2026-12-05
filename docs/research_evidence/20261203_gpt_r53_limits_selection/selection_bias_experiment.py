#!/usr/bin/env python3
"""R53 synthetic selection/frequency/leverage diagnostics; no trading access.

Run: python selection_bias_experiment.py --output selection_bias_results.json
Dependencies: numpy, scipy. This is NOT strategy economic qualification and
does not define a production gate. Every null candidate and replicate counts.
"""
import argparse
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import platform

import numpy as np
import scipy
from scipy.stats import norm

SEED = 20261203
N_GRID = (1, 10, 100, 1000, 10000)
REPLICATES = 2000
T = 252
SIGMA = .01
ALPHA = .05


def by_rejections(p, alpha=.05):
    p = np.asarray(p)
    m = p.shape[-1]
    h = np.sum(1 / np.arange(1, m + 1))
    ordered = np.sort(p, axis=-1)
    passed = ordered <= alpha * np.arange(1, m + 1) / (m * h)
    return passed.any(axis=-1)


def selection_experiment():
    # Exact sufficient statistics of 252 iid Gaussian daily NET returns.
    # True net expected return is zero for EVERY candidate; costs are already
    # in net returns. No backtest failure, zero-trade, or loss row is discarded.
    rng = np.random.default_rng(SEED)
    values = {n: [] for n in N_GRID}
    processed = 0
    while processed < REPLICATES:
        b = min(50, REPLICATES - processed)
        train_z = rng.standard_normal((b, max(N_GRID)))
        future_z = rng.standard_normal((b, max(N_GRID)))
        for n in N_GRID:
            x = train_z[:, :n]
            # The coarse engine rounds means to 0.1 bp; the fine engine reads
            # the exact same underlying history at full floating precision.
            approximate_mean = np.round(x * SIGMA / math.sqrt(T), 5)
            winner = approximate_mean.argmax(axis=1)
            exact_z = x[np.arange(b), winner]
            heldout_z = future_z[np.arange(b), winner]
            p = norm.sf(x)
            row = np.stack([
                approximate_mean[np.arange(b), winner] * math.sqrt(T) / SIGMA,
                exact_z, heldout_z,
                norm.sf(exact_z) <= ALPHA,
                norm.sf(exact_z) <= ALPHA / n,
                by_rejections(p),
                norm.sf(heldout_z) <= ALPHA,
            ], axis=1)
            values[n].append(row)
        processed += b
    rows = []
    for n in N_GRID:
        a = np.concatenate(values[n])
        rows.append(dict(
            candidates_per_replicate=n, replicates=REPLICATES,
            full_trial_denominator=REPLICATES*n, failed_or_dropped_trials=0,
            mean_best_coarse_sharpe=float(a[:, 0].mean()),
            mean_same_history_precise_sharpe=float(a[:, 1].mean()),
            mean_untouched_future_sharpe=float(a[:, 2].mean()),
            naive_significant_winners=int(a[:, 3].sum()),
            bonferroni_significant_winners=int(a[:, 4].sum()),
            by_any_rejection_replicates=int(a[:, 5].sum()),
            independent_future_significant_winners=int(a[:, 6].sum()),
            future_sharpe_mc_standard_error=float(a[:, 2].std(ddof=1)/math.sqrt(REPLICATES)),
        ))
    return dict(
        design="Nested candidate sets; fixed hypotheses; iid Gaussian net returns; known sigma; exact Gaussian sufficient statistics",
        train_periods=T, future_periods=T, daily_net_sigma=SIGMA, alpha=ALPHA,
        costs="Net returns already include costs; population net mean is zero for every candidate",
        maximum_unique_hypotheses_per_replicate=max(N_GRID),
        total_unique_train_hypotheses=REPLICATES*max(N_GRID),
        note="Annualized Sharpe uses known sigma and 252 periods; same-history fine computation adds precision, no new information",
        rows=rows,
    )


def exact_path_example():
    rng = np.random.default_rng(SEED + 1)
    r = rng.normal(0, SIGMA, size=(T, 10000))
    coarse = np.round(r, 3)
    future = rng.normal(0, SIGMA, size=(T, 10000))
    winner = int(np.argmax(coarse.mean(axis=0)))
    # Fixed winner, not re-picked using the future.
    sr = lambda x: float(x.mean()/x.std(ddof=1)*math.sqrt(252))
    return dict(candidates=10000, train_observations_per_candidate=T,
                future_observations_per_candidate=T, winner_column=winner,
                true_net_edge_all_candidates=0, failed_or_dropped_trials=0,
                coarse_same_history_sharpe=sr(coarse[:, winner]),
                precise_same_history_sharpe=sr(r[:, winner]),
                independent_future_sharpe=sr(future[:, winner]))


def repeated_look_counterexample():
    # This is a sufficient rejection event at each prefix, not a replacement
    # for BY. If the newly arriving p_i <= alpha/(i*H_i), BY MUST reject at
    # prefix i. Hence ever crossing is a rigorous lower bound on ever-BY.
    horizon = 1000
    replicates = 10000
    rng = np.random.default_rng(SEED + 2)
    h = np.cumsum(1/np.arange(1, horizon+1))
    threshold = ALPHA/(np.arange(1, horizon+1)*h)
    ever = final = 0
    for start in range(0, replicates, 100):
        p = rng.random((min(100, replicates-start), horizon))
        ever += int((p <= threshold).any(axis=1).sum())
        final += int(by_rejections(p).sum())
    return dict(alpha=ALPHA, horizon=horizon, replicates=replicates,
                full_trial_denominator=horizon*replicates,
                failed_or_dropped_trials=0,
                ever_by_sufficient_event_count=ever,
                ever_by_probability_lower_bound_exact=float(-np.expm1(np.log1p(-threshold).sum())),
                final_fixed_horizon_by_count=final,
                interpretation="Fixed-horizon FDR does not imply an anytime guarantee for every historical handoff. This alone does not establish a production eligibility defect.")


def pbo_example(source):
    if not source.exists():
        return dict(status="UNKNOWN", reason="frozen repo source absent")
    spec = importlib.util.spec_from_file_location("frozen_research_pbo", source)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rng = np.random.default_rng(SEED+3)
    a = rng.normal(0, .01, size=(128,128)).tolist()
    out = mod.cscv(a, partitions=8)
    # Elide bulky logits only in this SUMMARY. The full output and exact input
    # matrix are saved separately by main, so no trial is suppressed.
    return dict(source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                source_commit="3be0d1262476d83b2d4b90a40edfdbec31de5a44",
                input_returns=a, output=out)


def expectation_counterexample():
    policies = [dict(name="A", win_probability=.55, win_bps=100, loss_bps=80, cost_bps=5, frequency=10),
                dict(name="B", win_probability=.80, win_bps=20, loss_bps=100, cost_bps=5, frequency=40)]
    for p in policies:
        p["expected_net_bps_per_trade"] = p["win_probability"]*p["win_bps"]-(1-p["win_probability"])*p["loss_bps"]-p["cost_bps"]
        p["expected_net_bps_per_horizon_fixed_notional"] = p["frequency"]*p["expected_net_bps_per_trade"]
    leverage=[]
    for L in (1,5,10,20,50):
        leverage.append(dict(leverage=L, probability_up=.55, base_up_net=.01, base_down_net=-.01,
                             expected_arithmetic_return=L*.001,
                             expected_log_growth=.55*math.log1p(L*.01)+.45*math.log1p(-L*.01)))
    return dict(policies=policies,
                policy_assumptions="Illustrative fixed notional per sequential trade, no capacity claims; prices and costs specified before comparison",
                leverage=leverage,
                leverage_assumptions="iid known net +/-1% outcomes, 55% wins, linear exposure, no financing or liquidation model; real leverage can be worse. The toy optimum is NOT an allocation recommendation.")


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--output",type=Path,default=Path("selection_bias_results.json"))
    args=ap.parse_args()
    base=Path(__file__).resolve().parent
    result=dict(schema="R53_SYNTHETIC_SELECTION_DIAGNOSTIC_V1", seed=SEED,
                scope="SYNTHETIC_NOT_STRATEGY_QUALIFICATION_NOT_A_NEW_GATE",
                environment=dict(python=platform.python_version(),numpy=np.__version__,scipy=scipy.__version__),
                selection=selection_experiment(), exact_path_example=exact_path_example(),
                repeated_looks=repeated_look_counterexample(),
                expectation=expectation_counterexample())
    pbo=pbo_example(base/"statistics_sources/tools/research_pbo.py")
    if "output" in pbo:
        matrix=dict(columns=[f"null_{i:03d}" for i in range(128)],returns=pbo.pop("input_returns"))
        matrix_path=args.output.with_name("pbo_synthetic_input.json")
        matrix_path.write_text(json.dumps(matrix,allow_nan=False)+"\n")
        pbo["input_path"]=str(matrix_path)
        pbo["input_sha256"]=hashlib.sha256(matrix_path.read_bytes()).hexdigest()
    result["frozen_repo_pbo_execution"]=pbo
    result["script_sha256"]=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="frozen_repo_pbo_execution"},ensure_ascii=False,indent=2))
    if "output" in pbo:
        print(json.dumps({"pbo":{k:v for k,v in pbo["output"].items() if k not in ("logits","selection_counts")}},indent=2))


if __name__=="__main__":
    main()
