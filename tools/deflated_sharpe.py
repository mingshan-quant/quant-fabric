"""Deflated Sharpe ratio of a selected strategy, given how many trials it was chosen from (#1239 item 4).

Read-only and pure. Bailey and Lopez de Prado (2014), "The Deflated Sharpe
Ratio": the probabilistic Sharpe ratio against the Sharpe ratio the best of N
independent null trials would reach by luck,

    SR0 = sqrt(V[SR]) * ((1 - g) * Z^-1(1 - 1/N) + g * Z^-1(1 - 1/(N e)))
    DSR = Z( (SR - SR0) * sqrt(T - 1) / sqrt(1 - skew * SR + (kurt - 1) / 4 * SR^2) )

with g the Euler-Mascheroni constant and kurt the raw (normal = 3) kurtosis.
Every Sharpe ratio here is per period of the return series, not annualised;
the trial Sharpe ratios or their variance must use the same period.

N is the number of independent trials the candidate was selected from, counted
upstream (#1315 W7 ledgers); this module never guesses it. Without N, or with
an undefined variance or denominator, the deflated value is UNKNOWN and only
the probabilistic Sharpe ratio against zero is reported. The result is a
diagnostic to record next to a registration; it grants nothing.
"""
import argparse
import json
import math
import sys
from statistics import NormalDist

SCHEMA = "QF_DEFLATED_SHARPE_V1"
EULER_GAMMA = 0.5772156649015329
_Z = NormalDist()


def _finite_list(values, name, minimum):
    if (type(values) not in (list, tuple) or len(values) < minimum
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in values)):
        raise ValueError(name)
    return [float(v) for v in values]


def moments(returns):
    """Per-period Sharpe (sample sd), population skew and raw kurtosis."""
    x = _finite_list(returns, "returns", 3)
    t = len(x)
    mean = sum(x) / t
    dev = [v - mean for v in x]
    m2 = sum(d * d for d in dev) / t
    if m2 <= 0:
        raise ValueError("returns_constant")
    sd = math.sqrt(m2 * t / (t - 1))
    skew = (sum(d ** 3 for d in dev) / t) / m2 ** 1.5
    kurt = (sum(d ** 4 for d in dev) / t) / m2 ** 2
    return dict(periods=t, mean=mean, sd=sd, sharpe=mean / sd, skew=skew, kurtosis=kurt)


def expected_max_sharpe(n_trials, var_sharpe):
    """Expected maximum per-period Sharpe of N independent zero-skill trials."""
    if type(n_trials) is not int or n_trials < 1:
        raise ValueError("n_trials")
    if type(var_sharpe) not in (int, float) or not math.isfinite(var_sharpe) or var_sharpe < 0:
        raise ValueError("var_sharpe")
    if n_trials == 1:
        return 0.0
    return math.sqrt(var_sharpe) * ((1 - EULER_GAMMA) * _Z.inv_cdf(1 - 1 / n_trials)
                                    + EULER_GAMMA * _Z.inv_cdf(1 - 1 / (n_trials * math.e)))


def probabilistic_sharpe(sharpe, benchmark, periods, skew, kurtosis):
    """P(true Sharpe > benchmark); None when the variance term is not positive."""
    spread = 1 - skew * sharpe + (kurtosis - 1) / 4 * sharpe * sharpe
    if not spread > 0:
        return None
    return _Z.cdf((sharpe - benchmark) * math.sqrt(periods - 1) / math.sqrt(spread))


def deflated(returns, n_trials=None, *, trial_sharpes=None, var_sharpe=None):
    m = moments(returns)
    out = dict(schema=SCHEMA, **m, n_trials=n_trials, psr_vs_zero=probabilistic_sharpe(
        m["sharpe"], 0.0, m["periods"], m["skew"], m["kurtosis"]),
        expected_max_sharpe=None, dsr=None, status="UNKNOWN", reason=None,
        scope="DIAGNOSTIC_ONLY_NOT_A_QUALIFICATION")
    if trial_sharpes is not None and var_sharpe is not None:
        raise ValueError("give_trial_sharpes_or_var_sharpe_not_both")
    if trial_sharpes is not None:
        s = _finite_list(trial_sharpes, "trial_sharpes", 2)
        mu = sum(s) / len(s)
        var_sharpe = sum((v - mu) ** 2 for v in s) / (len(s) - 1)
    out["var_sharpe"] = var_sharpe
    if n_trials is None:
        out["reason"] = "n_trials_not_counted"
        return out
    if var_sharpe is None:
        out["reason"] = "trial_variance_missing"
        return out
    sr0 = expected_max_sharpe(n_trials, var_sharpe)
    out["expected_max_sharpe"] = sr0
    dsr = probabilistic_sharpe(m["sharpe"], sr0, m["periods"], m["skew"], m["kurtosis"])
    if dsr is None:
        out["reason"] = "non_positive_variance_term"
        return out
    out.update(dsr=dsr, status="COMPUTED")
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("input", help='JSON: {"returns": [...], "n_trials": N, "trial_sharpes" | "var_sharpe": ...}')
    args = parser.parse_args(argv)
    with open(args.input, encoding="utf-8") as stream:
        spec = json.load(stream, parse_constant=lambda name: (_ for _ in ()).throw(ValueError(name)))
    if type(spec) is not dict or set(spec) - {"returns", "n_trials", "trial_sharpes", "var_sharpe"}:
        raise ValueError("input_fields")
    out = deflated(spec.get("returns"), spec.get("n_trials"), trial_sharpes=spec.get("trial_sharpes"),
                   var_sharpe=spec.get("var_sharpe"))
    json.dump(out, sys.stdout, indent=1, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
