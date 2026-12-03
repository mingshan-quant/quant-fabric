#!/usr/bin/env python3
"""Minimal deterministic covariance counterexample, not realized market evidence.

python breadth_covariance_probe.py --output breadth_covariance_results.json

N equal-quality, equal-variance bets have common pairwise correlation rho.
These are direction-aligned active signal payoffs, not raw coin-price returns.
An equally weighted portfolio has variance rho + (1-rho)/N.
Its IR multiplier relative to one bet is sqrt(N/(1+(N-1)*rho)).
The covariance is valid for rho in [0,1]: a common factor plus independent noise.
No sampled data, strategy selection, live operations, or actual profit claim.
"""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np

SOURCE_URL="https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7382114856"


def compute(n, rho):
    cov=(1.0-rho)*np.eye(n)+rho*np.ones((n,n))
    weights=np.ones(n)/n
    direct_variance=float(weights@cov@weights)
    analytic_variance=rho+(1.0-rho)/n
    assert abs(direct_variance-analytic_variance)<1e-12
    effective_breadth=1.0/direct_variance
    return {"coins":n,"pairwise_correlation":rho,
            "direct_equal_weight_variance":direct_variance,
            "analytic_variance":analytic_variance,
            "effective_breadth_in_this_equal_weight_model":effective_breadth,
            "IR_multiplier_relative_to_one_equal_quality_bet":float(np.sqrt(effective_breadth))}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,
                   default=Path(__file__).with_name("breadth_covariance_results.json"))
    args=p.parse_args()
    cases=[]
    for rho in (0.0,0.2,1.0):
        n30,n100=compute(30,rho),compute(100,rho)
        ratio=n100["IR_multiplier_relative_to_one_equal_quality_bet"]/n30["IR_multiplier_relative_to_one_equal_quality_bet"]
        analytic=float(np.sqrt(100*(1+29*rho)/(30*(1+99*rho))))
        assert abs(ratio-analytic)<1e-12
        cases.append({"rho":rho,"30":n30,"100":n100,"IR_ratio_100_to_30":ratio})
    assert abs(cases[0]["IR_ratio_100_to_30"]-np.sqrt(100/30))<1e-12
    assert abs(cases[1]["IR_ratio_100_to_30"]-1.0439078454267837)<1e-12
    assert abs(cases[2]["IR_ratio_100_to_30"]-1.0)<1e-12
    result={
        "scope":"SYNTHETIC_ANALYTIC_COVARIANCE_COUNTEREXAMPLE",
        "claim_source":SOURCE_URL,
        "review_mode":"READ_CLAIM_FIRST_NOT_BLIND_REVIEW",
        "formula":"B_eff = N / (1 + (N-1)*rho), only in this equal-weight equal-variance model",
        "verified":"direct w.T @ covariance @ w equals the analytical expression",
        "cases":cases,
        "conclusion":"Coin count alone does not establish sqrt(N) information-ratio improvement.",
        "actual_30_to_100_profit_change":"UNKNOWN_NOT_TESTED",
        "scope_limits":["equal quality and variance fixed across bets",
                        "correlation is among direction-aligned signal payoffs, not raw coin returns",
                        "equal weights; general weights require w.T @ covariance @ w",
                        "no inference that actual universe expansion lowers returns",
                        "parameter variants and correlated bets are not independent breadth",
                        "costs, financing, funding and minimum-order feasibility are not modeled here"],
        "script_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()

