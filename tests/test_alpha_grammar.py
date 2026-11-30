"""Alpha grammar: typed enumeration, canonical identity, bit-exact rules, shards, factory end to end."""

import io
import json
import math
import os
import subprocess
import sys
from contextlib import redirect_stdout
from functools import lru_cache
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "tools"), str(HERE)]
import alpha_factory as A  # noqa: E402
import alpha_grammar as G  # noqa: E402
import vec_panel_screen as V  # noqa: E402

TOOL = HERE.parent / "tools" / "alpha_grammar.py"
SMALL = dict(fields=("ret_1h", "log_qvol"), windows=(24,))
RAW = ((("ret_24h", "log_qvol"), (6, 24), 2), (("ret_1h",), (24,), 3))        # alphabets small enough to list raw
RAW_FULL = (("ret_1h", "funding_rate_last"), (24,), 3)                       # 232,276 raw trees, opt-in
FULL = pytest.mark.skipif(not os.environ.get("QF_ALPHA_GRAMMAR_FULL"), reason="opt-in: about a minute")
Q, MIN_N = 0.2, 6


# ---------------------------------------------------------------- an independent reference

def _raw(fields, windows, max_depth):
    """Every raw tree of the typed shape with neg anywhere: no canonical form, no rule, no table."""
    unary = [("sign", None), ("cs_rank", None)] + [(op, d) for op in ("ts_mean", "ts_std", "delta", "ts_rank")
                                                   for d in windows]
    binary = [("ts_corr", d) for d in windows] + [("rank_mul", None), ("rank_div", None)]
    signed = lambda xs: [y for x in xs for y in (x, ("neg", (x,), None))]
    wrap = lambda xs: signed([(op, (x,), d) for x in xs for op, d in unary])
    pair = lambda xs, ys: signed([(op, (x, y), d) for x in xs for y in ys for op, d in binary])
    atoms = signed(list(fields))
    chains = wrap(atoms)
    out = list(atoms)
    for xs, more in ((atoms, max_depth), (pair(atoms, atoms), max_depth - 1),
                     (pair(chains, atoms + chains) + pair(atoms, chains), max_depth - 2)):
        out += [] if xs is atoms or more < 0 else xs
        for _ in range(max(more, 0)):
            xs = wrap(xs)
            out += xs
    return out


@lru_cache(maxsize=None)
def _reference(fields, windows, max_depth):
    """({normal form: depth}, [(canonical form the rules fold, first rule)]) over every raw typed tree."""
    forms, folded = {}, {}
    for node in _raw(fields, windows, max_depth):
        hits = []
        try:
            normal = G.normalize(node, hits)
        except ValueError:
            continue
        if A.depth(normal) <= max_depth:
            forms[G.text(normal)] = A.depth(normal)
            if hits and A.depth(node) <= max_depth:
                folded[G.text(A.canonical(node))] = hits[0]
    return forms, sorted(folded.items())


@pytest.fixture(scope="module")
def small():
    return list(G.expressions(3, **SMALL))


@pytest.fixture(scope="module")
def market():
    ms, opn, close, qvol, funding = V.synthetic(T=1100, N=30, seed=5)
    close = close.copy()
    close[np.random.default_rng(6).random(close.shape) < 0.01] = np.nan     # the cross-section size moves hourly
    return A.Panel(ms, opn, close, qvol, funding), V.eligible(opn, qvol), 400


def _discrete(T=400, N=6):
    """Values that tie exactly: whole quote volumes and prices on a half tick, so returns tie and are often 0."""
    rng = np.random.default_rng(2)
    qvol = (100000 + 1000 * rng.integers(-5, 6, (T, N))).astype(float)
    close = np.maximum(100 + rng.integers(-3, 4, (T, N)).cumsum(0) * 0.5, 50)
    ms = np.arange(T, dtype=np.int64) * V.HOUR
    funding = [(ms[::8], np.full(len(ms[::8]), 1e-4), close[::8, j]) for j in range(N)]
    return A.Panel(ms, close, close, qvol, funding), V.eligible(close, qvol), min(120, T // 2)


@pytest.fixture(scope="module")
def discrete():
    return _discrete()


def _books(panel, expr):
    """The book vec_panel_screen.book takes on every row from the panel's first usable one."""
    p, ok, start = panel
    S = p.eval(expr)
    taken = (V.book(S[r], ok[r], Q, MIN_N) for r in range(start, S.shape[0]))
    return [None if b is None else [b[0].tolist(), b[1].tolist()] for b in taken]


def _identical(panel, one, two):
    """The eligible coins in the same order with the same ties on every row, and the identical book on every row."""
    p, ok, start = panel
    a, b = (np.where(ok, p.eval(e), np.nan)[start:] for e in (one, two))
    return np.array_equal(A.cs_rank(a), A.cs_rank(b), equal_nan=True) and _books(panel, one) == _books(panel, two)


# ---------------------------------------------------------------- vocabulary and typing

def test_grammar_places_every_operator_and_field_of_the_language(small):
    assert G.UNTYPED == [] and set(A.FIELDS) == set(G.FIELD_THEME) and G.NONNEGATIVE < set(A.FIELDS)
    for op in G.UNARY + G.BINARY:
        spec = A.OPS[op]
        assert spec.arity == (2 if op in G.BINARY else 1)
        assert spec.windowed == (op in ("ts_mean", "ts_std", "delta", "ts_rank", "ts_corr"))
        assert spec.commutative == (op in ("ts_corr", "rank_mul"))
    assert {f for row in G.FAMILY_TABLE for f in row[1:]} == set(A.FAMILIES)
    ops = lambda node: set() if isinstance(node, str) else {node[0]}.union(*(ops(a) for a in node[1]))
    assert set().union(*(ops(A.parse(x.expr)) for x in small)) == set(A.OPS)
    assert {d for x in G.shard("liquidity", 3) for d in A.WINDOWS if ",%d)" % d in x.expr} == set(A.WINDOWS)
    for bad in (dict(fields=("ret_1h", "nope")), dict(fields=()), dict(windows=(1,))):
        with pytest.raises(ValueError, match="alpha_grammar_vocabulary"):
            G.Grammar(1, **bad)


def test_family_comes_from_the_fields_read_by_one_table():
    for fields, plain, mirror in (
            ({"ret_1h"}, "momentum", "reversal"), ({"ret_1h", "ret_24h"}, "momentum", "reversal"),
            ({"rvol_24h", "ret_24h"}, "volatility", "volatility"), ({"hl_range"}, "volatility", "volatility"),
            ({"log_qvol"}, "liquidity", "liquidity"), ({"log_qvol", "rvol_24h"}, "liquidity", "liquidity"),
            ({"log_qvol", "ret_1h", "rvol_24h"}, "volume_price", "volume_price"),
            ({"funding_rate_last", "log_qvol", "ret_1h"}, "funding", "funding")):
        assert (G.family_of(fields), G.family_of(fields, True)) == (plain, mirror)
    every = dict(include_templates=True)                                     # counts that no template list moves
    assert {f: G.count(f, 1, **every) for f in A.FAMILIES} == dict(momentum=52, reversal=52, volume_price=64,
                                                                    volatility=100, funding=164, liquidity=68)
    assert [x.expr for x in G.shard("funding", 0, 4, **every)] == [
        "funding_rate_last", "neg(funding_rate_last)", "ts_mean(funding_rate_last,6)",
        "neg(rank_div(ret_1h,neg(funding_rate_last)))"]


def test_sign_is_typed_out_exactly_where_it_cannot_be_negative(market):
    panel = market[0]
    for operand in ("log_qvol", "rvol_24h", "ts_std(ret_1h,24)", "ts_mean(log_qvol,24)", "cs_rank(ret_1h)",
                    "ts_rank(ret_1h,24)", "rank_mul(ret_1h,log_qvol)", "rank_div(ret_1h,log_qvol)",
                    "ts_mean(ts_rank(neg(ret_1h),24),6)"):
        expr = "ts_mean(sign(%s),24)" % operand
        assert G.prefilter(expr) == "sign_of_nonnegative"
        with pytest.raises(G.Untyped):
            G.normalize(expr)
        values = panel.eval("sign(%s)" % operand)
        values = values[np.isfinite(values)]
        assert values.size > 5000 and set(np.unique(values)) <= {0.0, 1.0}
        if A.parse(operand)[0] in G.RANKED or "ts_rank" in operand:
            assert (values == 1).all()                         # a rank: the sign is one number
    for operand in ("ret_1h", "funding_rate_last", "delta(log_qvol,24)", "ts_corr(ret_1h,log_qvol,24)"):
        assert G.prefilter("ts_mean(sign(%s),24)" % operand) is None
        values = panel.eval("sign(%s)" % operand)
        assert {-1.0, 1.0} <= set(np.unique(values[np.isfinite(values)]))
    assert G.text(G.normalize("ts_mean(sign(neg(sign(ret_1h))),6)")) == "neg(ts_mean(sign(ret_1h),6))"


# ---------------------------------------------------------------- the enumeration

def test_same_arguments_give_the_same_list_here_and_in_two_other_processes():
    here = [x.expr for x in G.shard("funding", 7, 50)]
    assert here == [x.expr for x in G.shard("funding", 7, 50)]
    assert here == [x.expr for x in G.Grammar().take("funding", 350, 400)]   # a table built again from nothing
    runs = []
    for seed in ("1", "2"):                                    # str hashing differs between the two
        done = subprocess.run([sys.executable, str(TOOL), "--shard", "funding", "7", "--size", "50"], check=True,
                              capture_output=True, text=True, env=dict(os.environ, PYTHONHASHSEED=seed))
        runs.append(json.loads(done.stdout))
    assert runs[0] == runs[1] and runs[0]["expressions"] == here and len(set(here)) == 50
    assert runs[0]["count"] == G.count("funding") and runs[0]["scope"] == "COARSE_RESEARCH_ONLY"


def test_whole_enumeration_to_depth_3_is_canonical_distinct_bounded_and_normal(small):
    assert len(small) == G.count(None, 3, **SMALL) == sum(G.count(f, 3, **SMALL) for f in A.FAMILIES) > 8000
    depths = []
    for x in small:
        node = A.parse(x.expr)
        assert G.text(node) == x.expr == G.text(A.canonical(x.expr))        # parses; is its own canonical form
        assert G.prefilter(x.expr) is None and A.lookback(node) <= 744
        assert x.family == G.family_of(A.fields_of(node), node[0] == "neg")
        assert x.template == "alpha_grammar:depth=%d" % A.depth(node)
        depths.append(A.depth(node))
    assert depths == sorted(depths) and set(depths) == {0, 1, 2, 3}          # breadth-first
    assert len({x.expr for x in small}) == len(small)                        # no canonical duplicate
    assert [x.expr for x in G.expressions(2, **SMALL)] == [x.expr for x in small if "depth=3" not in x.template]


@pytest.mark.parametrize("key", RAW + (pytest.param(RAW_FULL, marks=FULL),))
def test_enumeration_is_exactly_the_normal_forms_of_every_raw_typed_tree(key):
    fields, windows, depth = key
    forms, folded = _reference(*key)
    got = {x.expr: int(x.template[-1]) for x in G.expressions(depth, fields=fields, windows=windows,
                                                              include_templates=True)}
    assert got == forms and len(got) > 2500
    assert {rule for _, rule in folded} == set(G.RULES)                      # every rule folds something here
    assert not {expr for expr, _ in folded} & set(got)


def test_default_enumeration_has_no_duplicate_and_no_template():
    templates = {a.expr for a in A.enumerate_expressions()}
    kept = {G.text(G.normalize(e)) for e in templates}                       # 112 templates, 112 normal forms
    shallow = [x.expr for x in G.expressions(2)]                             # all of depth <= 2
    assert len(shallow) == G.count(None, 2) == 156498 - len(kept) == len(set(shallow))
    assert {G.text(A.canonical(e)) for e in shallow} == set(shallow)
    assert len(kept) == len(templates) > 100 and not (templates | kept) & set(shallow)
    assert {x.expr for x in G.expressions(2, include_templates=True)} - set(shallow) == kept
    g = G.grammar(3)
    assert g.templates_skipped == len(kept) and g.count() == 2701682 - len(kept)
    assert g.count(None, 3) - g.count(None, 2) == 2545184
    t = {c: g.t[c].astype(np.int64) for c in ("kind", "win", "a", "na", "b", "nb")}
    assert max(t["win"].max(), t["b"].max() + 1) < 1 << 12 and t["a"].max() < 1 << 28
    row = t["kind"] << 56 | t["win"] << 44 | t["a"] << 15 | t["na"] << 14 | t["b"] + 1 << 1 | t["nb"]
    assert len(np.unique(row)) == len(row) > 10 ** 6                         # no table row is built twice
    deep = [x for f in A.FAMILIES for i in (0, 9, 10 ** 5 // 100) for x in
            G.shard(f, G.count(f, 2) // 100 + 1 + i)]                        # 1800 spread over depth 3
    assert len({x.expr for x in deep}) == len(deep) == 1800
    for x in deep:
        node = A.parse(x.expr)
        assert G.text(A.canonical(x.expr)) == x.expr and A.depth(node) == 3 and G.prefilter(x.expr) is None
    assert A.warmup_split(deep, 744)[1] == [] and max(A.lookback(A.parse(x.expr)) for x in deep) <= 744 - 24


@FULL
def test_full_default_enumeration_to_depth_3_is_canonical_and_distinct():
    seen = set()
    for x in G.expressions(3):
        assert G.text(A.canonical(x.expr)) == x.expr
        seen.add(x.expr)
    assert len(seen) == G.count() == 2701682 - G.grammar(3).templates_skipped


def test_max_lookback_and_max_depth_bound_the_enumeration():
    kw = dict(fields=("ret_24h", "log_qvol"), windows=(72,), include_templates=True)
    wide = [x.expr for x in G.expressions(3, **kw)]
    look = lambda e: A.lookback(A.parse(e))
    assert max(map(look, wide)) == 25 + 72 + 72 + 72
    for bound, last in ((97, "delta(ret_24h,72)"), (96, "ts_mean(ret_24h,72)")):
        tight = [x.expr for x in G.expressions(3, max_lookback_hours=bound, **kw)]
        assert set(tight) == {e for e in wide if look(e) <= bound} and 0 < len(tight) < len(wide)
        assert max(map(look, tight)) == bound == look(last) and last in tight
    assert "delta(ret_24h,72)" not in tight
    assert [x.expr for x in G.expressions(3, max_lookback_hours=1, **kw)] == [
        "log_qvol", "neg(log_qvol)", "rank_mul(log_qvol,neg(log_qvol))", "neg(rank_mul(log_qvol,neg(log_qvol)))"]
    for depth in (0, 1, 2):
        assert [x.expr for x in G.expressions(depth, **kw)] == [e for e in wide if A.depth(A.parse(e)) <= depth]


def test_shards_partition_each_family_and_tell_exhaustion(small):
    for family in A.FAMILIES:
        whole = [x for x in small if x.family == family]
        n = G.count(family, 3, **SMALL)
        parts = [G.shard(family, i, 97, 3, **SMALL) for i in range(n // 97 + 2)]
        assert [x for part in parts for x in part] == whole and n == len(whole)      # union, in order
        assert len({x.expr for part in parts for x in part}) == n                    # pairwise disjoint
        assert [len(part) for part in parts] == [97] * (n // 97) + [n % 97, 0]
        low = G.count(family, 2, **SMALL)                                    # a lower max_depth is a prefix
        assert G.shard(family, 0, low + 1, 2, **SMALL) == whole[:low] and G.shard(family, 1, low + 1, 2, **SMALL) == []
    assert sum(G.count(f, 3, **SMALL) for f in ("funding", "volatility")) == 0       # no such field here
    for bad in (dict(family="momentum", index=-1), dict(family="momentum", index=0, size=0), dict(family="x", index=0)):
        with pytest.raises(ValueError, match="alpha_grammar_"):
            G.shard(**bad)
    for n in list(range(1, 200)) + [107367, 809240]:
        s = G._stride(n)
        assert math.gcd(s, n) == 1 and (n > 500 or sorted(p * s % n for p in range(n)) == list(range(n)))


def test_cli_counts_per_family_per_depth():
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert G.main(["--count", "--max-depth", "2", "--include-templates"]) == 0
    out = json.loads(buf.getvalue())
    assert out["schema"] == "QF_ALPHA_GRAMMAR_V1" and out["qualification"] == "NOT_GRANTED"
    assert out["depth"] == {"0": 10, "1": 490, "2": 155998} and out["total"] == 156498
    assert set(out["families"]) == set(A.FAMILIES) and out["templates_skipped"] == 0
    assert all(sum(v.values()) == G.count(f, 2, include_templates=True) for f, v in out["families"].items())
    for argv in ([], ["--count", "--shard", "funding", "0"], ["--shard", "carry", "0"]):
        with pytest.raises(SystemExit):
            G.main(argv)


# ---------------------------------------------------------------- the rules: the same bits, shown

INSTANCES = {
    # rule: (folded form, kept form)
    "rank_of_rank": [("rank_mul(cs_rank(ret_1h),log_qvol)", "rank_mul(log_qvol,ret_1h)"),
                     ("rank_div(neg(cs_rank(log_qvol)),cs_rank(ts_rank(ret_1h,24)))",
                      "rank_div(neg(log_qvol),ts_rank(ret_1h,24))"),
                     ("ts_std(cs_rank(neg(cs_rank(ret_24h))),24)", "ts_std(cs_rank(neg(ret_24h)),24)")],
    "rank_div_self": [("rank_div(ret_24h,neg(ret_24h))", "ret_24h"),
                      ("rank_div(neg(log_qvol),log_qvol)", "neg(log_qvol)"),
                      ("ts_std(cs_rank(rank_div(ret_1h,neg(ret_1h))),24)", "ts_std(cs_rank(ret_1h),24)")],
    "ts_rank_neg": [("ts_rank(neg(ret_24h),72)", "neg(ts_rank(ret_24h,72))"),
                    ("rank_mul(ts_rank(neg(ret_1h),24),rvol_24h)", "rank_mul(neg(ts_rank(ret_1h,24)),rvol_24h)"),
                    ("ts_rank(ts_rank(neg(log_qvol),6),24)", "neg(ts_rank(ts_rank(log_qvol,6),24))"),
                    ("ts_std(cs_rank(ts_rank(neg(log_qvol),6)),6)", "ts_std(cs_rank(neg(ts_rank(log_qvol,6))),6)"),
                    ("ts_std(ts_rank(ts_rank(neg(ret_1h),6),6),6)", "ts_std(ts_rank(neg(ts_rank(ret_1h,6)),6),6)")],
}
TWO_QUESTIONS = (
    # equal in real arithmetic only, so each side is enumerated; True: their books differ on the discrete panel
    ("delta(ts_mean(log_qvol,6),6)", "ts_mean(delta(log_qvol,6),6)", False),
    ("ts_mean(ts_mean(log_qvol,24),6)", "ts_mean(ts_mean(log_qvol,6),24)", False),
    ("delta(delta(log_qvol,24),6)", "delta(delta(log_qvol,6),24)", False),
    ("rank_div(ret_1h,log_qvol)", "neg(rank_div(log_qvol,ret_1h))", False),
    ("ts_mean(cs_rank(neg(log_qvol)),6)", "neg(ts_mean(cs_rank(log_qvol),6))", True),
    ("delta(cs_rank(neg(ret_1h)),6)", "neg(delta(cs_rank(ret_1h),6))", True),
    ("delta(ts_rank(neg(log_qvol),6),6)", "neg(delta(ts_rank(log_qvol,6),6))", True),
    ("ts_std(ts_rank(neg(log_qvol),24),6)", "ts_std(ts_rank(log_qvol,24),6)", False),
    ("ts_mean(ts_rank(neg(ret_1h),24),24)", "neg(ts_mean(ts_rank(ret_1h,24),24))", False),
    ("ts_corr(log_qvol,ts_rank(neg(ret_1h),24),24)", "neg(ts_corr(log_qvol,ts_rank(ret_1h,24),24))", False),
    ("ts_rank(delta(ts_rank(neg(log_qvol),6),6),6)", "neg(ts_rank(delta(ts_rank(log_qvol,6),6),6))", True),
)


@pytest.mark.parametrize("rule", sorted(G.RULES))
def test_each_rule_folds_two_forms_that_take_the_identical_book_on_every_row(market, discrete, rule):
    assert set(INSTANCES) == set(G.RULES) == {"rank_of_rank", "rank_div_self", "ts_rank_neg"}
    for folded, kept in INSTANCES[rule]:
        assert G.text(A.canonical(folded)) != G.text(A.canonical(kept))      # canonical alone keeps both
        assert G.prefilter(folded) == rule and G.prefilter(kept) is None
        assert G.text(G.normalize(folded)) == G.text(A.canonical(kept))
        for panel in (market, discrete):
            assert _identical(panel, folded, kept), (folded, kept)           # every row, no tie set aside
            booked = [b for b in _books(panel, kept) if b is not None]
            assert len(booked) >= 200 and len({str(b) for b in booked}) > 10  # a real, varying book


def test_a_spread_sample_of_everything_the_rules_fold_is_identical_on_every_row(market, discrete):
    per_rule = {rule: [] for rule in G.RULES}
    for key in RAW:
        for expr, rule in _reference(*key)[1]:
            per_rule[rule].append(expr)
    for rule, exprs in per_rule.items():
        assert len(exprs) >= 60, rule
        for expr in exprs[::len(exprs) // 20][:20]:
            kept = G.text(G.normalize(expr))
            assert kept != expr and G.prefilter(kept) is None
            assert _identical(market, expr, kept) and _identical(discrete, expr, kept), (rule, expr, kept)


def test_forms_equal_only_in_real_arithmetic_stay_two_questions(discrete):
    g = G.grammar(3, fields=("ret_1h", "log_qvol"), windows=(6, 24), include_templates=True)
    for one, two, differs in TWO_QUESTIONS:
        for expr in (one, two):
            assert G.prefilter(expr) is None and G.text(G.normalize(expr)) == expr and g.holds(expr), expr
        assert one != two and (not differs or _books(discrete, one) != _books(discrete, two)), (one, two)
    for absent in ("ts_rank(neg(log_qvol),6)", "rank_div(ret_1h,neg(ret_1h))", "ts_mean(sign(log_qvol),6)",
                   "rank_mul(log_qvol,cs_rank(ret_1h))", "ts_rank(log_qvol,72)", "ts_rank(ts_rank(log_qvol,6),6))"):
        assert not g.holds(absent), absent


def test_counterexample_a_mean_is_not_linear_on_a_window_it_finds_constant():
    # GPT 7280962164 on #946: ts_mean returns the last row on a window the evaluator finds constant. A jump to a
    # plateau with ripples of 2e-5 that rise across coins for five rows and fall on the sixth makes the two
    # orders of delta and ts_mean rank the six coins in exactly opposite order.
    x = np.ones((19, 6))
    x[7:] = 20
    x[13:18] += np.arange(6) * 2e-5
    x[18] += (5 - np.arange(6)) * 2e-5
    a, b = A.delta(A.ts_mean(x, 6), 6)[-1], A.ts_mean(A.delta(x, 6), 6)[-1]
    assert np.argsort(a).tolist() == np.argsort(b)[::-1].tolist() == [5, 4, 3, 2, 1, 0]
    assert np.diff(np.sort(a)).min() > 1e-6 and np.diff(np.sort(b)).min() > 1e-6     # no tie decides it


def test_counterexample_a_rank_above_turns_the_last_bit_into_a_rank_step():
    # Main 7283312727 on #946, on the real Panel / eligible / book path: six coins, 48 hours, whole quote volumes.
    # ts_rank(-x) = 7/6 - ts_rank(x) holds exactly, but through the delta the constant leaves a last-bit
    # difference; ranks tie exactly, so the outer ts_rank ranks them differently and the books differ.
    T, N = 48, 6
    qvol = (100000 + 1000 * np.random.default_rng(2).integers(-5, 6, (T, N))).astype(float)
    close, ms = np.full((T, N), 100.0), np.arange(T, dtype=np.int64) * V.HOUR
    funding = [(np.zeros(0, np.int64), np.zeros(0), np.zeros(0))] * N
    panel = (A.Panel(ms, close, close, qvol, funding), V.eligible(close, qvol), 24)
    one, two = "ts_rank(delta(ts_rank(neg(log_qvol),6),6),6)", "neg(ts_rank(delta(ts_rank(log_qvol,6),6),6))"
    a, b = _books(panel, one), _books(panel, two)
    assert [24 + i for i, (x, y) in enumerate(zip(a, b)) if x != y] == [25, 35, 36]
    assert (a[12], b[12]) == ([[4], [3]], [[2], [3]])                        # hour 36: long 4 against long 2
    for expr, top in ((one, [10, 11]), (two, [-3, -2])):                     # the cut is a whole rank step, 1/12
        assert np.sort(panel[0].eval(expr)[36] * 12).round(9).tolist()[-2:] == top
    inner = panel[0].eval("delta(ts_rank(neg(log_qvol),6),6)") - panel[0].eval("neg(delta(ts_rank(log_qvol,6),6))")
    assert 0 < np.nanmax(np.abs(inner)) <= 2.0 ** -52 and (inner[np.isfinite(inner)] != 0).sum() == 107
    listed = {x.expr for x in G.expressions(3, fields=("log_qvol",), windows=(6,))}
    assert {one, two, "neg(delta(ts_rank(log_qvol,6),6))", "delta(ts_rank(neg(log_qvol),6),6)"} <= listed
    assert G.prefilter(one) is None and G.prefilter(two) is None


def test_counterexample_a_sign_above_turns_the_last_bit_into_a_whole_step(discrete):
    # Main on #946, third counterexample: two differences in either order differ in the last bit around an
    # exact zero, and sign makes that a step of 1, a mean over six of them a step of 1/6.
    one = "ts_mean(sign(delta(delta(cs_rank(log_qvol),24),6)),6)"
    two = "ts_mean(sign(delta(delta(cs_rank(log_qvol),6),24)),6)"
    a, b = discrete[0].eval(one), discrete[0].eval(two)
    fin = np.isfinite(a) & np.isfinite(b)
    assert (int(fin.sum()), int((a[fin] != b[fin]).sum())) == (2184, 96)
    assert abs(np.abs(a[fin] - b[fin]).max() - 1 / 6) < 1e-12
    assert sum(x != y for x, y in zip(_books(discrete, one), _books(discrete, two))) == 5
    g = G.Grammar(5, fields=("log_qvol",), windows=(6, 24))
    assert g.holds(one) and g.holds(two) and G.prefilter(one) is None and G.prefilter(two) is None


def test_the_rewrites_of_alpha_factory_canonical_are_the_same_bits(market, discrete):
    # exact negation of every term and sum, squares of negated terms, commutative products, a rank of a rank
    for one, two in (("neg(neg(ret_1h))", "ret_1h"), ("ts_mean(neg(ret_1h),24)", "neg(ts_mean(ret_1h,24))"),
                     ("ts_mean(neg(funding_rate_last),24)", "neg(ts_mean(funding_rate_last,24))"),
                     ("delta(neg(log_qvol),6)", "neg(delta(log_qvol,6))"), ("ts_std(neg(ret_1h),24)", "ts_std(ret_1h,24)"),
                     ("sign(neg(ret_1h))", "neg(sign(ret_1h))"), ("cs_rank(cs_rank(ret_1h))", "cs_rank(ret_1h)"),
                     ("ts_corr(neg(ret_1h),log_qvol,24)", "neg(ts_corr(ret_1h,log_qvol,24))"),
                     ("ts_corr(log_qvol,ret_1h,24)", "ts_corr(ret_1h,log_qvol,24)"),
                     ("rank_mul(log_qvol,ret_1h)", "rank_mul(ret_1h,log_qvol)")):
        for panel in (market[0], discrete[0]):
            assert np.array_equal(panel.eval(one), panel.eval(two), equal_nan=True), (one, two)


# ---------------------------------------------------------------- into the factory, unchanged

def test_a_shard_of_100_runs_through_the_factory_end_to_end():
    alphas = G.shard("volume_price", 2)
    assert len(alphas) == 100 and all(type(a) is A.Alpha and a.family == "volume_price" for a in alphas)
    data = V.synthetic(T=1400, N=24, seed=2, gaps=False)                     # a delisted leg would be UNKNOWN
    assert A.warmup_split(alphas, 700) == (alphas, [])
    out = A.factory(*data, alphas, start=700, end=1399, rebalances=(24,), min_n=6, draws=19, seed=1)
    assert [(f["family"], f["status"]) for f in out["families"]] == [("volume_price", "SCREENED")]
    assert out["families"][0]["verdict"] in ("BEATS", "NOT") and out["counts"]["expressions"] == 100
    assert [r["expr"] for r in out["rows"]] == [a.expr for a in alphas]      # taken as written: already canonical
    assert len({r["id"] for r in out["rows"]}) == 100 == out["counts"]["complete"]
    ids = out["effective_ids"]
    assert len(set(ids)) == len(ids) == 100 - out["counts"]["redundant"] > 20
