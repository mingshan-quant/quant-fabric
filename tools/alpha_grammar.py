"""Typed expression grammar over the alpha_factory language. Research only, coarse tier, unwired.

alpha_factory.TEMPLATES is a hand-written list. This module enumerates the language itself,
deterministically, so a resident runner can ask for "the next 100 questions of family X" for as long as
the space lasts, and `count` says exactly how long that is. It only produces
alpha_factory.Alpha(expr, family, template) values; evaluation, books, the null and the
rank-correlation filter stay in alpha_factory.factory, unchanged.

Typing (what is enumerated). A *feature* is a field or one unary operator applied to a field, optionally
negated. An expression is
  * a chain of unary operators over a field (sign, cs_rank, ts_mean/ts_std/delta/ts_rank at each window),
  * one binary operator (ts_corr at each window, rank_mul, rank_div) over two features, or
  * a chain of unary operators over such a pair,
with neg wherever alpha_factory.canonical leaves it. So an expression holds at most one binary operator
and its operands have depth <= 1; every alpha_factory template has this shape. A binary operator inside
another, or deeper operands, would square the operand count at each level (a rough estimate for the
untyped language is 10^12 expressions at depth 3) and are not enumerated.
sign takes only a quantity that has a sign: of a non-negative one (NONNEGATIVE fields, ts_std, the rank
operators and trailing means of those) it is 1 except on exact zeros, a zero marker and not a direction.
Depth is alpha_factory.depth (operators other than neg).

Order. Breadth-first by depth. Inside one (family, depth) the order is a golden-ratio stride over the
construction table: position p reads table row (p * s) mod n, with s the least integer >= 0.618 n that
is coprime to n. It is a bijection, needs no random generator, and makes a shard a spread sample of the
operator forms instead of a run of near-identical neighbours. A (family, depth) list does not depend on
max_depth, so the sequence for a smaller max_depth is a prefix of the sequence for a larger one.

Identity. One expression per normal form: alpha_factory.canonical plus RULES. Each rule names two forms
with the same book (the same long and short coins at every rebalance row); tests/test_alpha_grammar.py
shows each on a random panel. The rules are identities in real arithmetic. In floating point
rank_of_rank and rank_div_self are exact; the others reorder arithmetic, so values that tie exactly
(ranks, signs, a piecewise-constant field) can round to a different order. Where that rounding reaches
only the root, the engine orders tied scores by it and the two forms may take a different one of two
tied coins at the quantile edge: a different tie-break of one question. Where a rank operator above
(ts_rank, cs_rank, rank_mul, rank_div) reads it, a tie in exact arithmetic becomes two ranks 1/2d or 1/2n
apart and the book changes on rows the scores decide (Main 7283312727 on #946: integer quote volumes,
ts_rank(delta(ts_rank(neg(log_qvol),6),6),6) against its folded form, 3 of 24 rows). So a rule that
rounds (ts_rank_neg through arithmetic, linear_order, rank_neg_linear) folds only where no rank operator
reads its rounding; there both forms are kept as different questions.

Family. FAMILY_TABLE maps the fields an expression reads to one of alpha_factory.FAMILIES; the first row
whose themes are all read wins, and a returns-only expression is momentum as written and reversal when
its root is neg (the mirror book), as in the templates. It is a label for the family-max null, not a
claim: ts_std(ret_1h,24) reads only returns and lands in momentum although it measures risk.

Templates. By default no emitted expression has the normal form of an alpha_factory template.
"""

import argparse
import json
import math
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import alpha_factory as A  # noqa: E402

UNARY = ("sign", "cs_rank", "ts_mean", "ts_std", "delta", "ts_rank")
BINARY = ("ts_corr", "rank_mul", "rank_div")
NAMES = ("field",) + UNARY + BINARY
KIND = {name: i for i, name in enumerate(NAMES)}
UNTYPED = sorted(set(A.OPS) - set(NAMES) - {"neg"})                  # operators this grammar cannot place
RANKED = ("cs_rank", "ts_rank", "rank_mul", "rank_div")              # values in (0, 1] or a ratio of them
NONNEGATIVE = {"log_qvol", "rvol_24h", "hl_range"}
SOURCE = "alpha_grammar"

FIELD_THEME = {"ret_1h": "return", "ret_24h": "return", "log_qvol": "volume", "funding_rate_last": "funding",
               "rvol_24h": "risk", "hl_range": "risk"}
FAMILY_TABLE = (
    # themes that must all be read, family as written, family when the root is neg
    (("funding",), "funding", "funding"),
    (("volume", "return"), "volume_price", "volume_price"),
    (("volume",), "liquidity", "liquidity"),
    (("risk",), "volatility", "volatility"),
    (("return",), "momentum", "reversal"),
)

RULES = {
    # name: (dropped form, kept form, reason). x, y: any sub-expression; d, e: windows.
    "rank_of_rank": ("rank_mul(cs_rank(x),y)", "rank_mul(x,y)",
                     "rank_mul and rank_div rank their operands and cs_rank is idempotent"),
    "ts_rank_neg": ("ts_rank(neg(x),d)", "neg(ts_rank(x,d))",
                    "ts_rank(-x,d) = (d+1)/d - ts_rank(x,d): the mirror plus one constant for every cell, which "
                    "each operator above cancels or carries to the root, where only the order is read. Not where "
                    "a rank operator reads it through arithmetic (delta, ts_mean, ts_std, ts_corr, sign): the "
                    "constant rounds differently there and splits ties the rank above reads"),
    "rank_div_flip": ("rank_div(y,x)", "neg(rank_div(x,y))",
                      "ranks are positive and v -> -1/v is increasing there, so at the root, where only the "
                      "cross-sectional order is read, the swapped ratio is the mirror; text order is kept"),
    "rank_div_self": ("rank_div(x,neg(x))", "x", "rank(x) / ((n+1)/n - rank(x)) is increasing in rank(x)"),
    "linear_order": ("delta(delta(x,e),d)", "delta(delta(x,d),e)",
                     "two differences commute term by term; the smaller window is kept inside (d < e), where no "
                     "rank operator reads the two groupings' different rounding. Not "
                     "ts_mean: the evaluator returns the last row instead of the mean on a window it finds "
                     "constant, so delta(ts_mean(x,d),e), ts_mean(delta(x,e),d) and two means in either "
                     "order are different books (a step with ripples of 2e-5 reverses the whole ranking)"),
    "rank_neg_linear": ("ts_mean(cs_rank(neg(x)),d)", "neg(ts_mean(cs_rank(x),d))",
                        "cs_rank(-x) = (n+1)/n - cs_rank(x); through ts_mean and delta that is the mirror plus "
                        "one number per row, which leaves the cross-sectional order unchanged; at the root only, "
                        "since a rank operator above would read the rounding"),
}
TYPING = {"sign_of_nonnegative": "sign(x) for a non-negative x is 1 except on exact zeros; for a rank it is 1"}


class Untyped(ValueError):
    """An expression outside the typing (a sign of a non-negative quantity)."""


def text(node):
    if isinstance(node, str):
        return node
    op, args, d = node
    return op + "(" + ",".join([text(a) for a in args] + ([str(d)] if d is not None else [])) + ")"


def _is(node, op):
    return not isinstance(node, str) and node[0] == op


def _neg(node):
    return node[1][0] if _is(node, "neg") else ("neg", (node,), None)


def _split(node):
    return (node[1][0], True) if _is(node, "neg") else (node, False)


def _nonnegative(node):
    if isinstance(node, str):
        return node in NONNEGATIVE
    return node[0] in RANKED or node[0] == "ts_std" or node[0] == "ts_mean" and _nonnegative(node[1][0])


def _linear(op, a, d, hit, ranked=False):
    """op(a, d): a delta over a wider delta is written with the windows ascending outward, unless a rank
    operator above reads the two groupings' rounding (ranked). A ts_mean is never moved (see
    RULES["linear_order"])."""
    if op == "delta" and _is(a, "delta") and a[2] > d and not ranked:
        hit("linear_order")
        return ("delta", (_linear("delta", a[1][0], d, hit),), a[2])
    return (op, (a,), d)


RANK_OPS = ("cs_rank", "ts_rank", "rank_mul", "rank_div")             # read their operands' order, ties exact


def _norm(node, ctx, hit, ranked=False, arith=False):
    """Normal form of a canonical node. ctx R: the root, where only the cross-sectional order is read; O: an
    operand of cs_rank, rank_mul or rank_div, the same; L: a ts_mean/delta chain directly below R or O;
    V: the values are read. ranked: a rank operator (RANK_OPS) is above this node; arith: an arithmetic
    operator lies between this node and the nearest such rank operator. A rule that rounds folds only
    where no rank operator reads its rounding (see the module docstring)."""
    if isinstance(node, str):
        return node
    op, args, d = node
    if op == "neg":
        return _neg(_norm(args[0], ctx, hit, ranked, arith))
    if op == "cs_rank":
        if ctx in "RO":                                   # transparent here: its operand takes its place
            hit("rank_of_rank")
            return _norm(args[0], "O", hit, ranked, arith)
        a = _norm(args[0], "O", hit, True, False)
        if ctx == "L" and not ranked and _is(a, "neg"):
            hit("rank_neg_linear")
            return _neg(("cs_rank", (a[1][0],), None))
        return ("cs_rank", (a,), None)
    if op in BINARY:
        rk = op != "ts_corr"
        (a, fa), (b, fb) = [(_norm(x, "O", hit, True, False), False) if rk
                            else _split(_norm(x, "V", hit, ranked, True)) for x in args]
        if text(a) == text(b):
            raise ValueError("alpha_trivial_same_arguments:" + text(node))
        if op == "rank_div" and ctx in "RO" and text(_neg(a)) == text(b):
            hit("rank_div_self")
            return a
        if op == "rank_div" and ctx == "R" and text(a) > text(b):
            hit("rank_div_flip")
            return _neg(("rank_div", (b, a), None))
        if A.OPS[op].commutative:
            a, b = sorted((a, b), key=text)
        return _neg((op, (a, b), d)) if fa != fb else (op, (a, b), d)
    linear = op in ("ts_mean", "delta")
    below = (True, False) if op == "ts_rank" else (ranked, True)
    a, flip = _split(_norm(args[0], "L" if linear and ctx in "ROL" else "V", hit, *below))
    if op == "ts_std":
        return ("ts_std", (a,), d)
    if op == "sign":
        if _nonnegative(a):
            hit("sign_of_nonnegative")
            raise Untyped("alpha_sign_of_nonnegative:" + text(node))
        out = a if _is(a, "sign") else ("sign", (a,), None)
    elif op == "ts_rank":
        if flip and ranked and arith:                     # a rank above reads (d+1)/d's rounding: kept
            return ("ts_rank", (_neg(a),), d)
        if flip:
            hit("ts_rank_neg")
        out = ("ts_rank", (a,), d)
    else:
        out = _linear(op, a, d, hit, ranked)
    return _neg(out) if flip else out


def canonical(expr):
    """alpha_factory.canonical to its fixed point: one pass leaves sign(neg(sign(x))) as neg(sign(sign(x)))."""
    node = A.canonical(expr)
    while A.canonical(node) != node:
        node = A.canonical(node)
    return node


def normalize(expr, hits=None):
    """The kept representative (node) of an expression's book. Raises ValueError where
    alpha_factory.canonical does, and Untyped for an expression that holds a sign of a non-negative."""
    hit = (lambda name: None) if hits is None else hits.append
    node = canonical(expr)
    for _ in range(8):                  # a cs_rank or rank_div folded at the root lifts its operand to the root
        out = canonical(_norm(node, "R", hit))
        if out == node:
            return out
        node = out
    raise AssertionError("alpha_grammar_normal_form_not_reached:" + text(node))


def prefilter(expr):
    """None when the canonical expression is its own representative, else the first rule that folds it."""
    hits = []
    try:
        same = normalize(expr, hits) == canonical(expr)
    except Untyped:
        return hits[-1]
    return None if same else hits[0]


def family_of(fields, negated=False):
    themes = {FIELD_THEME[f] for f in fields}
    for need, plain, mirror in FAMILY_TABLE:
        if themes.issuperset(need):
            return mirror if negated else plain
    raise ValueError("alpha_grammar_no_family:" + ",".join(sorted(fields)))


def _stride(n):
    s = max(1, math.ceil(n * 0.6180339887498949))
    while math.gcd(s, n) != 1:
        s += 1
    return s


class Grammar:
    """The construction table: one row per unsigned normal sub-expression, built level by level in numpy.

    Columns: kind/win the root operator and window; a, b the operand rows and na, nb their neg; fs the
    fields read (bit set); lb alpha_factory.lookback; dep the depth; nonneg for the sign typing; csn a
    cs_rank of a negated operand or a ts_mean/delta chain over one (rank_neg_linear, folded at the root
    only); obad rows that are folded wherever only the order is read (a cs_rank, rank_div(x,neg(x))); flip a
    rank_div whose operands are not in text order, folded at the root only; tsn a ts_rank of a negated
    operand, folded unless arithmetic lies between it and a rank operator above; need a row that is normal
    only below a rank operator (RANK_OPS): arithmetic over a tsn, or a delta over a wider delta
    (linear_order), and arithmetic over such a row.
    """

    COLUMNS = (("kind", np.int8), ("win", np.int16), ("a", np.int32), ("b", np.int32), ("na", bool), ("nb", bool),
               ("fs", np.uint8), ("lb", np.int32), ("dep", np.int8), ("nonneg", bool), ("csn", bool), ("obad", bool),
               ("flip", bool), ("tsn", bool), ("need", bool))

    def __init__(self, max_depth=3, max_lookback_hours=744, fields=None, windows=None, include_templates=False):
        have = set(A.FIELDS) - {"hl_range"} if fields is None else set(fields)
        self.fields = tuple(f for f in A.FIELDS if f in have)
        self.windows = tuple(sorted(set(A.WINDOWS if windows is None else windows)))
        if UNTYPED or have - set(FIELD_THEME) or not 0 < len(self.fields) == len(have) <= 8 \
                or any(int(d) != d or not 2 <= d < 1 << 15 for d in self.windows):
            raise ValueError("alpha_grammar_vocabulary:" + ",".join(UNTYPED + sorted(have - set(FIELD_THEME))))
        self.max_depth, self.max_lookback = int(max_depth), int(max_lookback_hours)
        self.t = {name: np.zeros(0, kind) for name, kind in self.COLUMNS}
        for k in range(self.max_depth + 1):
            self._new = []
            if k == 0:
                self._put(k, "field", 0, np.arange(len(self.fields)))
            else:
                self._unary(k)
            if k in (1, 2):
                self._binary(k)
            for name, kind in self.COLUMNS:
                self.t[name] = np.concatenate([self.t[name]] + [r[name].astype(kind) for r in self._new])
        self._emit(include_templates)

    # ---- table construction

    def _put(self, k, op, d, a, b=None, na=None, nb=None, obad=None, flip=None, tsn=None, need=None):
        t, n = self.t, len(a)
        z = np.zeros(n, bool)
        na, nb = z if na is None else na, z if nb is None else nb
        if op == "field":
            fs = (1 << a).astype(np.uint8)
            inner = np.array([A.FIELDS[f].lookback for f in self.fields])[a]
            nonneg, csn = np.array([f in NONNEGATIVE for f in self.fields])[a], z
        else:
            fs = t["fs"][a] if b is None else t["fs"][a] | t["fs"][b]
            inner = t["lb"][a] if b is None else np.maximum(t["lb"][a], t["lb"][b])
            nonneg = ~z if op in RANKED or op == "ts_std" else t["nonneg"][a] if op == "ts_mean" else z
            csn = na if op == "cs_rank" else t["csn"][a] if op in ("ts_mean", "delta") else z
            if op not in RANK_OPS:                                     # arithmetic carries need up
                need = (z if need is None else need) | t["need"][a] | t["tsn"][a]
                if b is not None:
                    need = need | t["need"][b] | t["tsn"][b]
        lb = inner + (d if op == "delta" else d - 1 if d else 0)        # alpha_factory.lookback
        row = dict(kind=np.full(n, KIND[op]), win=np.full(n, d), a=a, b=np.full(n, -1) if b is None else b,
                   na=na, nb=nb, fs=fs, lb=lb, dep=np.full(n, k), nonneg=nonneg, csn=csn,
                   obad=(~z if op == "cs_rank" else z) | (z if obad is None else obad),
                   flip=z if flip is None else flip, tsn=z if tsn is None else tsn,
                   need=z if need is None or op in RANK_OPS or op == "field" else need)
        keep = lb <= self.max_lookback
        self._new.append({name: np.asarray(row[name])[keep] for name, _ in self.COLUMNS})

    def _unary(self, k):
        t = self.t
        p = np.flatnonzero(t["dep"] == k - 1)
        kind, win = t["kind"][p], t["win"][p]
        self._put(k, "sign", 0, p[(kind != KIND["sign"]) & ~t["nonneg"][p]])
        ordered = p[~t["obad"][p] & ~t["tsn"][p]]
        for negated in (False, True):
            self._put(k, "cs_rank", 0, ordered, na=np.full(len(ordered), negated))
        for d in self.windows:
            self._put(k, "ts_mean", d, p)
        for d in self.windows:
            self._put(k, "ts_std", d, p)
        for d in self.windows:
            self._put(k, "delta", d, p, need=(kind == KIND["delta"]) & (win > d))
        plain = p[~t["tsn"][p]]
        for d in self.windows:
            self._put(k, "ts_rank", d, plain)
        for d in self.windows:
            self._put(k, "ts_rank", d, plain, na=np.ones(len(plain), bool), tsn=np.ones(len(plain), bool))

    def _binary(self, k):
        t = self.t
        feature = np.flatnonzero((t["dep"] <= k - 1) & (t["kind"] < KIND["ts_corr"]))
        i, j = np.triu_indices(len(feature), 1)
        deepest = np.maximum(t["dep"][feature[i]], t["dep"][feature[j]]) == k - 1
        for d in self.windows:
            self._put(k, "ts_corr", d, feature[i][deepest], feature[j][deepest])
        ordered = feature[~t["obad"][feature] & ~t["tsn"][feature]]
        u, g = np.repeat(ordered, 2), np.tile([False, True], len(ordered))      # signed operands
        names = [text(_neg(self.node(x)) if y else self.node(x)) for x, y in zip(u.tolist(), g.tolist())]
        rank = np.empty(len(names), np.int64)
        rank[sorted(range(len(names)), key=names.__getitem__)] = np.arange(len(names))
        for op in ("rank_mul", "rank_div"):
            i, j = np.triu_indices(len(u), 1) if op == "rank_mul" else np.nonzero(~np.eye(len(u), dtype=bool))
            deepest = np.maximum(t["dep"][u[i]], t["dep"][u[j]]) == k - 1
            i, j = i[deepest], j[deepest]
            div = op == "rank_div"
            self._put(k, op, 0, u[i], u[j], g[i], g[j], obad=u[i] == u[j] if div else None,
                      flip=rank[i] > rank[j] if div else None)

    # ---- rows to expressions

    def node(self, u):
        t = self.t
        kind, d = int(t["kind"][u]), int(t["win"][u])
        if kind == KIND["field"]:
            return self.fields[int(t["a"][u])]
        args = [self.node(int(t["a"][u]))]
        if t["na"][u]:
            args[0] = _neg(args[0])
        if t["b"][u] >= 0:
            b = self.node(int(t["b"][u]))
            args.append(_neg(b) if t["nb"][u] else b)
            if A.OPS[NAMES[kind]].commutative:
                args.sort(key=text)
        return (NAMES[kind], tuple(args), d or None)

    def expr(self, code):
        u, negated = divmod(int(code), 2)
        return text(_neg(self.node(u)) if negated else self.node(u))

    def _find(self, node, key):
        """Table row of an unsigned normal node of depth <= 2, or None."""
        if isinstance(node, str):
            return self.fields.index(node) if node in self.fields else None
        op, args, d = node
        parts = [(self._find(a, key), negated) for a, negated in map(_split, args)]
        if any(u is None for u, _ in parts):
            return None
        for order in (parts, parts[::-1]) if A.OPS[op].commutative else (parts,):
            (a, na), (b, nb) = (order + [(-1, False)])[:2]
            if (KIND[op], d or 0, a, na, b, nb) in key:
                return key[KIND[op], d or 0, a, na, b, nb]
        return None

    def _emit(self, include_templates):
        t = self.t
        family = np.zeros((1 << len(self.fields), 2), np.int8)
        for fs in range(1, 1 << len(self.fields)):
            read = [f for i, f in enumerate(self.fields) if fs >> i & 1]
            family[fs] = [A.FAMILIES.index(family_of(read, negated)) for negated in (False, True)]
        skip = set()
        if not include_templates:
            shallow = int(np.searchsorted(t["dep"], 2, "right"))
            key = {row: u for u, row in enumerate(zip(*(t[c][:shallow].tolist()
                                                        for c in ("kind", "win", "a", "na", "b", "nb"))))}
            for alpha in A.enumerate_expressions(fields=self.fields):
                try:
                    node, negated = _split(normalize(alpha.expr))
                except Untyped:
                    continue
                u = self._find(node, key)
                if u is not None:
                    skip.add(2 * u + negated)
        self.templates_skipped = len(skip)
        root = np.flatnonzero(~t["obad"] & ~t["flip"] & ~t["csn"] & ~t["tsn"] & ~t["need"]
                              & (t["kind"] != KIND["sign"]))
        codes = np.stack([2 * root, 2 * root + 1], 1).ravel()
        codes = codes[~np.isin(codes, np.fromiter(skip, np.int64, len(skip)))]
        fam, dep = family[t["fs"][codes // 2], codes % 2], t["dep"][codes // 2]
        self.lists = {(f, k): codes[(fam == i) & (dep == k)]
                      for i, f in enumerate(A.FAMILIES) for k in range(self.max_depth + 1)}

    # ---- the stable order

    def count(self, family=None, max_depth=None):
        top = self.max_depth if max_depth is None else int(max_depth)
        return sum(len(v) for (f, k), v in self.lists.items() if k <= top and family in (None, f))

    def counts(self):
        return {f: {str(k): len(self.lists[f, k]) for k in range(self.max_depth + 1)} for f in A.FAMILIES}

    def take(self, family, start, stop):
        """Alpha values at positions [start, stop) of the family's sequence (depth-major, strided)."""
        if family not in A.FAMILIES:
            raise ValueError("alpha_grammar_family:" + str(family))
        out, base = [], 0
        for k in range(self.max_depth + 1):
            codes = self.lists[family, k]
            n = len(codes)
            s = _stride(n) if n else 0
            for p in range(max(start, base) - base, min(stop, base + n) - base):
                out.append(A.Alpha(self.expr(codes[p * s % n]), family, "%s:depth=%d" % (SOURCE, k)))
            base += n
        return out


@lru_cache(maxsize=4)
def _grammar(max_depth, max_lookback_hours, fields, windows, include_templates):
    return Grammar(max_depth, max_lookback_hours, fields, windows, include_templates)


def grammar(max_depth=3, max_lookback_hours=744, fields=None, windows=None, include_templates=False):
    """The cached table for these arguments; every function below takes the same options."""
    return _grammar(int(max_depth), int(max_lookback_hours), None if fields is None else tuple(sorted(fields)),
                    None if windows is None else tuple(sorted(windows)), bool(include_templates))


def count(family=None, max_depth=3, **options):
    """Exact number of expressions of a family (of all families when None) up to max_depth."""
    return grammar(max_depth, **options).count(family)


def shard(family, index, size=100, max_depth=3, **options):
    """The index-th block of `size` expressions of a family; shorter, then empty, once the family is exhausted."""
    if index < 0 or size < 1:
        raise ValueError("alpha_grammar_shard_range")
    return grammar(max_depth, **options).take(family, index * size, (index + 1) * size)


def expressions(max_depth=3, family=None, **options):
    """Every expression, breadth-first by depth; inside a depth by family, then the stable order."""
    g = grammar(max_depth, **options)
    for k in range(g.max_depth + 1):
        for f in A.FAMILIES if family is None else (family,):
            base = g.count(f, k - 1)
            yield from g.take(f, base, base + len(g.lists[f, k]))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--count", action="store_true", help="expressions per family per depth, as JSON")
    p.add_argument("--shard", nargs=2, metavar=("FAMILY", "INDEX"), help="one shard's expressions, as JSON")
    p.add_argument("--size", type=int, default=100)
    p.add_argument("--max-depth", type=int, default=3)
    p.add_argument("--max-lookback-hours", type=int, default=744)
    p.add_argument("--include-templates", action="store_true")
    a = p.parse_args(argv)
    if a.count == bool(a.shard):
        p.error("exactly one of --count and --shard")
    options = dict(max_lookback_hours=a.max_lookback_hours, include_templates=a.include_templates)
    g = grammar(a.max_depth, **options)
    out = dict(schema="QF_ALPHA_GRAMMAR_V1", **A.SCOPE, max_depth=g.max_depth, fields=list(g.fields),
               windows=list(g.windows), **options)
    if a.count:
        by = g.counts()
        out.update(families=by, total=g.count(), templates_skipped=g.templates_skipped,
                   depth={str(k): sum(v[str(k)] for v in by.values()) for k in range(g.max_depth + 1)})
    else:
        family, index = a.shard[0], int(a.shard[1])
        if family not in A.FAMILIES:
            p.error("family must be one of " + ", ".join(A.FAMILIES))
        out.update(family=family, index=index, size=a.size, count=g.count(family),
                   expressions=[x.expr for x in shard(family, index, a.size, a.max_depth, **options)])
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
