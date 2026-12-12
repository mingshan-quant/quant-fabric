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

Identity. One expression per normal form: alpha_factory.canonical plus RULES. A rule folds two forms only
where they are the same bit for bit at every point that reads them: the same order and the same ties for
every input, by an argument about counts and exact negation and never about real-number arithmetic.
Three rules pass; RULES gives each argument. What is equal only in real arithmetic stays two questions: two
differences in either order, a mean or a difference of ranks against its mirror, a rank ratio against the
swapped one, and ts_rank(neg(x)) below delta, ts_mean, ts_std or ts_corr. The two forms round differently
in the last bit, values that tie exactly (ranks, whole volumes, zero returns) then tie in one form and
not in the other, and the next ts_rank, cs_rank or sign turns that bit into a whole step (#946, three
counterexamples pinned in tests/test_alpha_grammar.py). Folding too little costs evaluations that the
rank-correlation filter marks REDUNDANT; folding too much loses a question.

Family. FAMILY_TABLE maps the fields an expression reads to one of alpha_factory.FAMILIES; the first row
whose themes are all read wins, and a returns-only expression is momentum as written and reversal when
its root is neg (the mirror book), as in the templates. It is a label for the family-max null, not a
claim: ts_std(ret_1h,24) reads only returns and lands in momentum although it measures risk.
EXTRA_FAMILY_TABLE is read before FAMILY_TABLE: an expression that reads taker flow is order_flow, else
one that reads trade size or trade count is activity, whatever else it reads; only then do the six rows
apply. So the extra inputs move no expression of the six families (each keeps its sequence, position by
position, when those fields are added), and what the new inputs add is counted in
alpha_factory.EXTRA_FAMILIES alone.

Fields. The default is alpha_factory.BASE_FIELDS. EXTENDED_FIELDS adds hl_range (risk) and the fields that
read the kline extras (taker_imb: flow; trade_size, trades: activity), on request only (fields=,
--extended-fields); the two extra families exist only in a grammar that has their fields.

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
NONNEGATIVE = {"log_qvol", "rvol_24h", "hl_range", "trades"}        # taker_imb is signed; trade_size is a log
SOURCE = "alpha_grammar"
EXTENDED_FIELDS = A.BASE_FIELDS + A.EXTRA_FIELDS                     # every field; needs the panel extras

FIELD_THEME = {"ret_1h": "return", "ret_24h": "return", "log_qvol": "volume", "funding_rate_last": "funding",
               "rvol_24h": "risk", "hl_range": "risk", "taker_imb": "flow", "trade_size": "activity",
               "trades": "activity"}
FAMILY_TABLE = (
    # themes that must all be read, family as written, family when the root is neg
    (("funding",), "funding", "funding"),
    (("volume", "return"), "volume_price", "volume_price"),
    (("volume",), "liquidity", "liquidity"),
    (("risk",), "volatility", "volatility"),
    (("return",), "momentum", "reversal"),
)
EXTRA_FAMILY_TABLE = (
    # read first, in this order: alpha_factory.EXTRA_FAMILIES
    (("flow",), "order_flow", "order_flow"),
    (("activity",), "activity", "activity"),
)

RULES = {
    # name: (dropped form, kept form, why the two are the same bits wherever they are read)
    "rank_of_rank": ("rank_mul(cs_rank(x),y)", "rank_mul(x,y)",
                     "an operand of cs_rank, rank_mul or rank_div is read only through its own cross-sectional "
                     "rank, and the rank of a rank is the same counts: same order, same ties, same bits"),
    "rank_div_self": ("rank_div(x,neg(x))", "x",
                      "rank(x) / rank(-x): coins tied in x hold bit-equal ranks, so one quotient; a higher x has "
                      "a larger numerator and a smaller denominator, each at least 1/2n apart, and a correctly "
                      "rounded division is monotone, so the quotients are in the order of x. Folded where only "
                      "that cross-sectional order is read: the root and the operand of cs_rank"),
    "ts_rank_neg": ("ts_rank(neg(x),d)", "neg(ts_rank(x,d))",
                    "with m the count (less + less-or-equal) of x in its window, the forms are (2d - m + 1) / 2d "
                    "and -(m + 1) / 2d: one decreasing function of one integer each, so equal counts give equal "
                    "bits and different counts differ by 1/2d in both. Folded where only the order of the "
                    "ts_rank's own values is read: the root, an operand of cs_rank, rank_mul, rank_div, and the "
                    "operand of another ts_rank. Below delta, ts_mean, ts_std or ts_corr the constant "
                    "(d+1)/d meets arithmetic and the two are different questions; both are kept"),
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


def _norm(node, ctx, hit):
    """Normal form of a canonical node. ctx O: only the cross-sectional order of this node's values is read
    (the root, an operand of cs_rank, rank_mul, rank_div); T: only their order in time (the operand of
    ts_rank); V: the values (delta, ts_mean, ts_std, ts_corr, sign). neg is exact and keeps the context."""
    if isinstance(node, str):
        return node
    op, args, d = node
    if op == "neg":
        return _neg(_norm(args[0], ctx, hit))
    if op == "cs_rank":
        a = _norm(args[0], "O", hit)
        if ctx == "O":
            hit("rank_of_rank")
            return a
        return ("cs_rank", (a,), None)
    if op in BINARY:
        ranked = op != "ts_corr"
        (a, fa), (b, fb) = [(_norm(x, "O", hit), False) if ranked else _split(_norm(x, "V", hit)) for x in args]
        if text(a) == text(b):
            raise ValueError("alpha_trivial_same_arguments:" + text(node))
        if op == "rank_div" and ctx == "O" and text(_neg(a)) == text(b):
            hit("rank_div_self")
            return a
        if A.OPS[op].commutative:
            a, b = sorted((a, b), key=text)
        return _neg((op, (a, b), d)) if fa != fb else (op, (a, b), d)
    a, flip = _split(_norm(args[0], "T" if op == "ts_rank" else "V", hit))
    if op == "ts_std":
        return ("ts_std", (a,), d)
    if op == "sign":
        if _nonnegative(a):
            hit("sign_of_nonnegative")
            raise Untyped("alpha_sign_of_nonnegative:" + text(node))
        out = a if _is(a, "sign") else ("sign", (a,), None)
    elif op == "ts_rank" and flip and ctx == "V":             # its values meet arithmetic above: not the mirror
        return ("ts_rank", (_neg(a),), d)
    else:
        if op == "ts_rank" and flip:
            hit("ts_rank_neg")
        out = (op, (a,), d)
    return _neg(out) if flip else out


def normalize(expr, hits=None):
    """The kept representative (node) of an expression. Raises ValueError where alpha_factory.canonical
    does, and Untyped for an expression that holds a sign of a non-negative."""
    hit = (lambda name: None) if hits is None else hits.append
    return A.canonical(_norm(A.canonical(expr), "O", hit))


def prefilter(expr):
    """None when the canonical expression is its own representative, else the first rule that folds it."""
    hits = []
    try:
        same = normalize(expr, hits) == A.canonical(expr)
    except Untyped:
        return hits[-1]
    return None if same else hits[0]


def family_of(fields, negated=False):
    themes = {FIELD_THEME[f] for f in fields}
    for need, plain, mirror in EXTRA_FAMILY_TABLE + FAMILY_TABLE:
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
    fields read (bit set); lb alpha_factory.lookback; dep the depth; nonneg for the sign typing; obad rows
    that are folded wherever only the cross-sectional order is read (a cs_rank, rank_div(x,neg(x))); tsn a
    ts_rank of a negated operand, a row of its own only below delta, ts_mean, ts_std and ts_corr.
    """

    COLUMNS = (("kind", np.int8), ("win", np.int16), ("a", np.int32), ("b", np.int32), ("na", bool), ("nb", bool),
               ("fs", np.uint16), ("lb", np.int32), ("dep", np.int8), ("nonneg", bool), ("obad", bool), ("tsn", bool))

    def __init__(self, max_depth=3, max_lookback_hours=744, fields=None, windows=None, include_templates=False):
        have = set(A.BASE_FIELDS) if fields is None else set(fields)
        self.fields = tuple(f for f in A.FIELDS if f in have)
        self.windows = tuple(sorted(set(A.WINDOWS if windows is None else windows)))
        if UNTYPED or have - set(FIELD_THEME) or not 0 < len(self.fields) == len(have) <= 16 \
                or any(int(d) != d or not 2 <= d < 1 << 15 for d in self.windows):
            raise ValueError("alpha_grammar_vocabulary:" + ",".join(UNTYPED + sorted(have - set(FIELD_THEME))))
        themes = {FIELD_THEME[f] for f in self.fields}
        self.families = A.FAMILIES + tuple(f for need, f, _ in EXTRA_FAMILY_TABLE if themes.issuperset(need))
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

    def _put(self, k, op, d, a, b=None, na=None, nb=None, obad=None, tsn=False):
        t, n = self.t, len(a)
        z = np.zeros(n, bool)
        na, nb = z if na is None else na, z if nb is None else nb
        if op == "field":
            fs = (1 << a).astype(np.uint16)
            inner = np.array([A.FIELDS[f].lookback for f in self.fields])[a]
            nonneg = np.array([f in NONNEGATIVE for f in self.fields])[a]
        else:
            fs = t["fs"][a] if b is None else t["fs"][a] | t["fs"][b]
            inner = t["lb"][a] if b is None else np.maximum(t["lb"][a], t["lb"][b])
            nonneg = ~z if op in RANKED or op == "ts_std" else t["nonneg"][a] if op == "ts_mean" else z
        lb = inner + (d if op == "delta" else d - 1 if d else 0)        # alpha_factory.lookback
        row = dict(kind=np.full(n, KIND[op]), win=np.full(n, d), a=a, b=np.full(n, -1) if b is None else b,
                   na=na, nb=nb, fs=fs, lb=lb, dep=np.full(n, k), nonneg=nonneg,
                   obad=(~z if op == "cs_rank" else z) | (z if obad is None else obad), tsn=np.full(n, tsn))
        keep = lb <= self.max_lookback
        self._new.append({name: np.asarray(row[name])[keep] for name, _ in self.COLUMNS})

    def _unary(self, k):
        t = self.t
        p = np.flatnonzero(t["dep"] == k - 1)
        self._put(k, "sign", 0, p[(t["kind"][p] != KIND["sign"]) & ~t["nonneg"][p]])
        ordered, timed = p[~t["obad"][p] & ~t["tsn"][p]], p[~t["tsn"][p]]
        for negated in (False, True):
            self._put(k, "cs_rank", 0, ordered, na=np.full(len(ordered), negated))
        for op in ("ts_mean", "ts_std", "delta"):
            for d in self.windows:
                self._put(k, op, d, p)
        for d in self.windows:
            self._put(k, "ts_rank", d, timed)
        for d in self.windows:
            self._put(k, "ts_rank", d, timed, na=np.ones(len(timed), bool), tsn=True)

    def _binary(self, k):
        t = self.t
        feature = np.flatnonzero((t["dep"] <= k - 1) & (t["kind"] < KIND["ts_corr"]))
        i, j = np.triu_indices(len(feature), 1)
        deepest = np.maximum(t["dep"][feature[i]], t["dep"][feature[j]]) == k - 1
        for d in self.windows:
            self._put(k, "ts_corr", d, feature[i][deepest], feature[j][deepest])
        ordered = feature[~t["obad"][feature] & ~t["tsn"][feature]]
        u, g = np.repeat(ordered, 2), np.tile([False, True], len(ordered))      # signed operands
        for op in ("rank_mul", "rank_div"):
            i, j = np.triu_indices(len(u), 1) if op == "rank_mul" else np.nonzero(~np.eye(len(u), dtype=bool))
            deepest = np.maximum(t["dep"][u[i]], t["dep"][u[j]]) == k - 1
            i, j = i[deepest], j[deepest]
            self._put(k, op, 0, u[i], u[j], g[i], g[j], obad=u[i] == u[j] if op == "rank_div" else None)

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

    def _find(self, node):
        """Table row of an unsigned normal node, or None."""
        if isinstance(node, str):
            return self.fields.index(node) if node in self.fields else None
        op, args, d = node
        parts = [(self._find(a), negated) for a, negated in map(_split, args)]
        if any(u is None for u, _ in parts):
            return None
        t = self.t
        lo, hi = np.searchsorted(t["dep"], A.depth(node), "left"), np.searchsorted(t["dep"], A.depth(node), "right")
        for order in (parts, parts[::-1]) if A.OPS[op].commutative else (parts,):
            want = dict(zip(("a", "na", "b", "nb"), [v for part in (order + [(-1, False)])[:2] for v in part]),
                        kind=KIND[op], win=d or 0)
            rows = np.flatnonzero(np.logical_and.reduce([t[c][lo:hi] == v for c, v in want.items()]))
            if rows.size:
                return int(lo + rows[0])
        return None

    def holds(self, expr):
        """Whether the expression is enumerated here: typed, normal, inside the bounds, not a skipped template."""
        try:
            node, negated = _split(A.canonical(expr))
            u = None if normalize(expr) != A.canonical(expr) else self._find(node)
        except ValueError:
            return False
        return u is not None and any(np.isin(2 * u + negated, codes) for (f, k), codes in self.lists.items()
                                     if k == self.t["dep"][u])

    def _emit(self, include_templates):
        t = self.t
        family = np.zeros((1 << len(self.fields), 2), np.int8)
        for fs in range(1, 1 << len(self.fields)):
            read = [f for i, f in enumerate(self.fields) if fs >> i & 1]
            family[fs] = [A.ALL_FAMILIES.index(family_of(read, negated)) for negated in (False, True)]
        skip = set()
        for alpha in () if include_templates else A.enumerate_expressions(fields=self.fields):
            try:
                node, negated = _split(normalize(alpha.expr))
            except Untyped:
                continue
            u = self._find(node)
            if u is not None:
                skip.add(2 * u + negated)
        self.templates_skipped = len(skip)
        root = np.flatnonzero(~t["obad"] & ~t["tsn"] & (t["kind"] != KIND["sign"]))
        codes = np.stack([2 * root, 2 * root + 1], 1).ravel()
        codes = codes[~np.isin(codes, np.fromiter(skip, np.int64, len(skip)))]
        fam, dep = family[t["fs"][codes // 2], codes % 2], t["dep"][codes // 2]
        self.lists = {(f, k): codes[(fam == i) & (dep == k)]
                      for i, f in enumerate(A.ALL_FAMILIES) for k in range(self.max_depth + 1)}
        self.field_lists = {}

    # ---- the stable order

    def _codes(self, family, depth, required_field):
        codes = self.lists[family, depth]
        if required_field is None:
            return codes
        key = family, depth, required_field
        if key not in self.field_lists:
            bit = 1 << self.fields.index(required_field)
            self.field_lists[key] = codes[(self.t["fs"][codes // 2] & bit) != 0]
        return self.field_lists[key]

    def count(self, family=None, max_depth=None, *, required_field=None):
        top = self.max_depth if max_depth is None else int(max_depth)
        return sum(len(self._codes(f, k, required_field)) for f, k in self.lists if k <= top and family in (None, f))

    def counts(self):
        return {f: {str(k): len(self.lists[f, k]) for k in range(self.max_depth + 1)} for f in self.families}

    def take(self, family, start, stop, *, required_field=None):
        """Alpha values at positions [start, stop) of the family's sequence (depth-major, strided)."""
        if family not in A.ALL_FAMILIES:
            raise ValueError("alpha_grammar_family:" + str(family))
        out, base = [], 0
        for k in range(self.max_depth + 1):
            codes = self._codes(family, k, required_field)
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


def count(family=None, max_depth=3, *, required_field=None, **options):
    """Exact number of expressions of a family (of all families when None) up to max_depth."""
    return grammar(max_depth, **options).count(family, required_field=required_field)


def shard(family, index, size=100, max_depth=3, *, required_field=None, **options):
    """The index-th block of `size` expressions of a family; shorter, then empty, once the family is exhausted."""
    if index < 0 or size < 1:
        raise ValueError("alpha_grammar_shard_range")
    return grammar(max_depth, **options).take(family, index * size, (index + 1) * size, required_field=required_field)


def expressions(max_depth=3, family=None, **options):
    """Every expression, breadth-first by depth; inside a depth by family, then the stable order."""
    g = grammar(max_depth, **options)
    for k in range(g.max_depth + 1):
        for f in g.families if family is None else (family,):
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
    p.add_argument("--extended-fields", action="store_true",
                   help="EXTENDED_FIELDS: also hl_range and the fields and families that read the kline extras")
    a = p.parse_args(argv)
    if a.count == bool(a.shard):
        p.error("exactly one of --count and --shard")
    options = dict(max_lookback_hours=a.max_lookback_hours, include_templates=a.include_templates)
    fields = EXTENDED_FIELDS if a.extended_fields else None
    g = grammar(a.max_depth, fields=fields, **options)
    out = dict(schema="QF_ALPHA_GRAMMAR_V1", **A.SCOPE, max_depth=g.max_depth, fields=list(g.fields),
               windows=list(g.windows), **options)
    if a.count:
        by = g.counts()
        out.update(families=by, total=g.count(), templates_skipped=g.templates_skipped,
                   depth={str(k): sum(v[str(k)] for v in by.values()) for k in range(g.max_depth + 1)})
    else:
        family, index = a.shard[0], int(a.shard[1])
        if family not in g.families:
            p.error("family must be one of " + ", ".join(g.families))
        out.update(family=family, index=index, size=a.size, count=g.count(family),
                   expressions=[x.expr for x in shard(family, index, a.size, a.max_depth, fields=fields, **options)])
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
