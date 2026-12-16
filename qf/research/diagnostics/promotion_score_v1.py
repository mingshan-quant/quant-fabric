"""Offline arithmetic on independently verified, immutable ledger inputs.

No candidate files, signing, order instructions or writes. A result is a research
measurement only. Production must authenticate the registry, fees, data windows
and Freqtrade analysis receipts before constructing any of these values.
"""
from dataclasses import dataclass
from decimal import Decimal, localcontext
from math import e, isfinite, sqrt
from statistics import NormalDist, stdev
import re

try:
    import qf.research.diagnostics.promotion_criteria_v1 as criteria
except ModuleNotFoundError as error:
    if error.name != "qf.research.diagnostics.promotion_criteria_v1":
        raise
    from core.producer import promotion_criteria_v1 as criteria

VERSION = "promotion-score-v1"
LIMIT = Decimal("0.20")
MIN_FORWARD_PERIODS = 30  # Scaling statistics only. Never delays a first minimum-size sample.
SIGNIFICANCE = 0.95
EULER = 0.5772156649015329


def require(value, reason):
    if not value:
        raise ValueError(reason)


def pin(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


@dataclass(frozen=True)
class Window:
    # UTC seconds. The terminal value at end is included in the last interval.
    start: int
    end: int
    step: int
    capital: Decimal

    def length(self):
        require(all(type(i) is int for i in (self.start, self.end, self.step))
                and 0 < self.start < self.end and self.step > 0
                and (self.end - self.start) % self.step == 0, "grid")
        require(money(self.capital) and self.capital > 0, "capital")
        return (self.end - self.start) // self.step


@dataclass(frozen=True)
class Interval:
    # Non-overlapping account-currency components, gross before all costs.
    close: int
    gross: Decimal  # Mark-to-market change, including unrealized P&L, excluding costs and transfers.
    commission: Decimal
    funding: Decimal  # signed credit or debit
    slippage: Decimal
    unfilled: Decimal
    completed_trades: int


def money(x):
    return (type(x) is Decimal and x.is_finite() and x.as_tuple().exponent >= -18
            and abs(x) < Decimal("1e18"))


def path(window, periods):
    require(type(periods) is tuple and len(periods) == window.length(), "incomplete series")
    with localcontext() as ctx:
        ctx.prec = 60
        level = peak = window.capital
        dd, trades, series, net = Decimal(0), 0, [], []
        for n, row in enumerate(periods, 1):
            require(type(row.close) is int and row.close == window.start + n * window.step,
                    "missing, duplicated or out-of-order interval")
            require(type(row.completed_trades) is int and row.completed_trades >= 0, "trade count")
            costs = row.commission, row.slippage, row.unfilled
            require(all(money(v) for v in (*costs, row.gross, row.funding))
                    and min(costs) >= 0, "cost evidence")
            gain = row.gross + row.funding - sum(costs)
            series.append(gain / level)
            net.append(gain)
            level += gain
            require(level > 0, "equity exhausted")
            trades += row.completed_trades
            peak = max(peak, level)
            dd = max(dd, 1 - level / peak)
        return trades, (level - window.capital) / window.capital, dd, tuple(net), tuple(series)


@dataclass(frozen=True)
class Trial:
    registration: str
    candidate: str
    frozen_at: int
    development: Window
    validation_start: int
    risk_limit: Decimal
    trade_floor: int


@dataclass(frozen=True)
class Analysis:
    registration: str
    candidate: str
    window: Window
    command: str
    report_sha256: str
    authenticated: bool
    passed: bool


def development(trial, periods, lookahead, recursive):
    """The validation split is inside development, never the post-freeze holdout."""
    w = trial.development
    trades, net, dd, gains, _ = path(w, periods)
    require(pin(trial.registration) and pin(trial.candidate)
            and type(trial.frozen_at) is int and w.end <= trial.frozen_at, "freeze binding")
    require(money(trial.risk_limit) and 0 < trial.risk_limit <= LIMIT, "risk limit")
    require(type(trial.validation_start) is int and w.start < trial.validation_start < w.end
            and (trial.validation_start - w.start) % w.step == 0, "validation boundary")
    for report, mode in ((lookahead, "lookahead-analysis"), (recursive, "recursive-analysis")):
        require(report.registration == trial.registration and report.candidate == trial.candidate
                and report.window == w and report.command == mode and pin(report.report_sha256)
                and report.authenticated is True and type(report.passed) is bool, "analysis binding")
    require(lookahead.report_sha256 != recursive.report_sha256, "duplicate analysis")
    cut = (trial.validation_start - w.start) // w.step
    with localcontext() as ctx:
        ctx.prec = 60
        consistent = sum(gains[:cut]) > 0 and sum(gains[cut:]) > 0
    _, reasons, version = criteria.decide(
        trades=trades, net_after_costs=net, max_drawdown=dd, oos_sign_consistent=consistent,
        lookahead_free=lookahead.passed, minimum_trades=trial.trade_floor,
        max_drawdown_limit=trial.risk_limit)
    if not recursive.passed:
        reasons.append("recursive not cleared")
    if dd >= LIMIT:
        reasons.append("drawdown circuit threshold")
    return dict(version=VERSION, criteria=version, registration=trial.registration,
                candidate=trial.candidate, net=net, drawdown=dd, reasons=tuple(reasons),
                research_pass=not reasons, economic_qualification="NOT_GRANTED")


def _sharpe(values):
    observations = [float(v) for v in values]
    deviation = stdev(observations)
    require(deviation > 0, "constant series")
    average = sum(observations) / len(observations)
    return average / deviation


def forward(trial, window, registry, series):
    """DSR-style diagnostic, unannualized aligned net returns, no grant.

    Bailey and López de Prado, 2014, equations 1–2. Treat every registered
    trial as independent for the trials approximation. Drawdown is sampled at
    grid boundaries, so the venue account breaker remains authoritative. No replacement of
    missing trial results by zero, no use of this statistic to admit a first run.
    """
    require(type(trial.frozen_at) is int and trial.development.end <= trial.frozen_at <= window.start
            and window.length() >= 3, "forward boundary")
    ids = registry["registration_record_ids"]
    n = registry["cumulative_search_count"]
    require(type(n) is int and n >= 1 and type(ids) is tuple and n == len(ids) == len(set(ids))
            and all(pin(i) for i in ids) and trial.registration in ids and set(ids) == set(series),
            "incomplete trial family")
    require(type(registry["frozen_at"]) is int and trial.frozen_at <= registry["frozen_at"] <= window.start
            and registry["window"] == window and set(registry["candidate_by_id"]) == set(ids)
            and registry["candidate_by_id"][trial.registration] == trial.candidate
            and pin(trial.candidate), "forward registration")
    normal = NormalDist()
    ratios = []
    for key in ids:
        candidate, periods = series[key]
        require(pin(candidate) and registry["candidate_by_id"][key] == candidate, "trial binding")
        _, net, drawdown, _, returns = path(window, periods)
        sr = _sharpe(returns)
        ratios.append(sr)
        if key == trial.registration:
            selected, profit, risk = sr, net, drawdown
            r = [float(x) for x in returns]
    benchmark = 0.
    if n > 1:
        require(stdev(ratios) > 0, "trial dispersion unknown")
        benchmark = stdev(ratios) * ((1 - EULER) * normal.inv_cdf(1 - 1/n)
                                    + EULER * normal.inv_cdf(1 - 1/(n*e)))
    t = len(r)
    mean = sum(r) / t
    centered = [v - mean for v in r]
    variance = sum(d*d for d in centered) / t
    require(variance > 0, "return dispersion unknown")
    skew = sum(d**3 for d in centered) / t / variance**1.5
    kurt = sum(d**4 for d in centered) / t / variance**2
    denom = 1 - skew * selected + (kurt - 1) * selected**2 / 4
    require(isfinite(denom) and denom > 0, "invalid adjustment")
    probability = normal.cdf((selected - benchmark) * sqrt((t - 1) / denom))
    require(isfinite(probability) and money(trial.risk_limit)
            and 0 < trial.risk_limit <= LIMIT, "invalid probability or risk bound")
    return dict(version=VERSION, registration=trial.registration, candidate=trial.candidate,
                net=profit, adjusted_probability=probability, trials=n, periods=t,
                forward_statistical_pass=(t >= MIN_FORWARD_PERIODS and profit > 0
                                          and probability >= SIGNIFICANCE
                                          and risk < LIMIT and risk <= trial.risk_limit),
                economic_qualification="NOT_GRANTED")
