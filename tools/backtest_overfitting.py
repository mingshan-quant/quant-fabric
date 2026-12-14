"""Probability of backtest overfitting by combinatorially symmetric cross-validation (#1240 research quality).

Read-only and pure. Bailey, Borwein, Lopez de Prado and Zhu (2017), "The
Probability of Backtest Overfitting". Input is one strategy family: N
configurations, each with the same T per-period returns. Rows are split into S
equal contiguous blocks; for every choice of S/2 blocks as in-sample, the
configuration with the best in-sample Sharpe ratio is ranked out of sample.
With w its out-of-sample relative rank (1..N, ties averaged, divided by N+1),
the logit is ln(w / (1 - w)), and

    PBO = share of splits whose logit is <= 0

i.e. how often the in-sample winner lands at or below the out-of-sample median.
Rows beyond the last full block are dropped and reported. The value describes
the family that was tried; it grants nothing and changes no threshold.
"""
import argparse
import itertools
import json
import math
import statistics
import sys

SCHEMA = "QF_BACKTEST_OVERFITTING_V1"
MAX_SPLITS = 20_000


def _sharpe(values):
    sd = statistics.stdev(values)
    return statistics.fmean(values) / sd if sd > 0 else (math.inf if statistics.fmean(values) > 0 else
                                                          -math.inf if statistics.fmean(values) < 0 else 0.0)


def _ranks(values):
    order = sorted(range(len(values)), key=values.__getitem__)
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def pbo(columns, blocks=16):
    """columns: N lists of T per-period returns, one list per configuration."""
    if type(blocks) is not int or blocks < 2 or blocks % 2:
        raise ValueError("blocks_must_be_even")
    if type(columns) not in (list, tuple) or len(columns) < 2:
        raise ValueError("need_two_configurations")
    length = None
    for col in columns:
        if (type(col) not in (list, tuple)
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in col)):
            raise ValueError("returns")
        if length is None:
            length = len(col)
        elif len(col) != length:
            raise ValueError("unequal_lengths")
    size = length // blocks
    if size < 2:
        raise ValueError("too_few_rows_per_block")
    if math.comb(blocks, blocks // 2) > MAX_SPLITS:
        raise ValueError("too_many_splits")
    n = len(columns)
    cut = [[col[b * size:(b + 1) * size] for b in range(blocks)] for col in columns]
    logits, degradation = [], []
    for chosen in itertools.combinations(range(blocks), blocks // 2):
        rest = [b for b in range(blocks) if b not in chosen]
        ins = [_sharpe([v for b in chosen for v in c[b]]) for c in cut]
        outs = [_sharpe([v for b in rest for v in c[b]]) for c in cut]
        best = max(range(n), key=lambda i: (ins[i], -i))
        w = _ranks(outs)[best] / (n + 1)
        logits.append(math.log(w / (1 - w)))
        if math.isfinite(ins[best]) and math.isfinite(outs[best]):
            degradation.append((ins[best], outs[best]))
    below = sum(1 for x in logits if x <= 0)
    return dict(
        schema=SCHEMA, configurations=n, rows=length, rows_used=size * blocks,
        rows_dropped=length - size * blocks, blocks=blocks, splits=len(logits),
        pbo=below / len(logits), logit_median=statistics.median(logits),
        winner_sharpe_in_sample_median=statistics.median(i for i, _ in degradation) if degradation else None,
        winner_sharpe_out_of_sample_median=statistics.median(o for _, o in degradation) if degradation else None,
        winner_out_of_sample_negative_share=(sum(1 for _, o in degradation if o < 0) / len(degradation)
                                             if degradation else None),
        scope="DIAGNOSTIC_ONLY_NOT_A_QUALIFICATION")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("input", help='JSON: {"columns": [[r, ...], ...]}, one list per configuration')
    parser.add_argument("--blocks", type=int, default=16)
    args = parser.parse_args(argv)
    with open(args.input, encoding="utf-8") as stream:
        spec = json.load(stream, parse_constant=lambda name: (_ for _ in ()).throw(ValueError(name)))
    if type(spec) is not dict or set(spec) != {"columns"}:
        raise ValueError("input_fields")
    json.dump(pbo(spec["columns"], args.blocks), sys.stdout, indent=1, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
