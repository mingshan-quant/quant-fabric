"""Causal expression-panel signals, shared by historical and forward consumers.

This module computes targets, never orders, stake, costs or qualification.  Its
only alpha and selection implementations are alpha_factory.Panel.eval and
vec_panel_screen.book.  A Freqtrade candle opened at d is closed at d + HOUR;
the target for that row executes no earlier than d + HOUR.  Therefore the
research panel contains a synthetic, unread current row at that execution time.

The closed-bar eligibility convention is exactly the `prior_activity` used by
run_research_block.export_fine_book.  Historical acceptance additionally needs
the exporter's equality proof against eligibility using actual execution opens.
No current/future open is read to manufacture that proof here.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Mapping

import numpy as np
import pandas as pd

# Both names are existing repository modules, not copies of their operators.
try:
    from tools import alpha_factory as A
except ImportError:  # Freqtrade strategy paths can expose tools directly.
    import alpha_factory as A

V = A.V
HOUR_MS = V.HOUR


class PanelInputUnavailable(ValueError):
    """A required real input is absent; it must not be replaced by a zero."""


def _hour(value, name):
    if type(value) is not int or value < 0 or value % HOUR_MS:
        raise ValueError("expression_panel_clock:" + name)
    return value


@dataclass(frozen=True)
class PanelSpec:
    expression: str
    pairs: tuple[str, ...]
    rebalance_hours: int
    quantile: float
    min_n: int
    first_execution_ms: int
    # A finite research endpoint is explicit; frame length never creates one.
    last_execution_ms: int | None = None

    def __post_init__(self):
        pairs = tuple(self.pairs)
        if (len(pairs) < 2 or any(type(p) is not str or not p for p in pairs)
                or len(set(pairs)) != len(pairs)):
            raise ValueError("expression_panel_pairs")
        object.__setattr__(self, "pairs", pairs)
        if type(self.expression) is not str:
            raise ValueError("expression_panel_expression")
        node = A.canonical(self.expression)
        object.__setattr__(self, "expression", A._text(node))
        if (type(self.rebalance_hours) is not int or self.rebalance_hours < 1
                or type(self.min_n) is not int or self.min_n < 2
                or isinstance(self.quantile, bool) or not isinstance(self.quantile, (float, int))
                or not math.isfinite(self.quantile) or not 0 < self.quantile <= .5):
            raise ValueError("expression_panel_selection")
        _hour(self.first_execution_ms, "first_execution_ms")
        if self.last_execution_ms is not None:
            _hour(self.last_execution_ms, "last_execution_ms")
            if (self.last_execution_ms <= self.first_execution_ms
                    or (self.last_execution_ms - self.first_execution_ms)
                    % (self.rebalance_hours * HOUR_MS)):
                raise ValueError("expression_panel_terminal_clock")

    @classmethod
    def from_mapping(cls, value):
        if not isinstance(value, Mapping):
            raise ValueError("expression_panel_spec")
        return cls(**dict(value))

    @property
    def warmup_hours(self):
        return max(24, A.lookback(A.parse(self.expression)))

    @property
    def input_columns(self):
        """Real bar columns used by this AST, shared with the live adapter."""
        fields = A.fields_of(A.parse(self.expression))
        required = set()
        for field in fields:
            required.update(A.INPUTS.get(A.FIELDS[field].needs, ()))
        if "trade_size" in fields:
            # The archive extras route uses actual quote turnover; its
            # base-volume * close fallback changes this field's meaning.
            required.add("quote_volume")
        return frozenset(required)


def _date_index(values, label, *, hourly=True):
    try:
        dates = pd.DatetimeIndex(values)
    except (TypeError, ValueError) as exc:
        raise ValueError("expression_panel_peer_clock:" + label) from exc
    if dates.tz is None or dates.hasnans or dates.has_duplicates or not dates.is_monotonic_increasing:
        raise ValueError("expression_panel_peer_clock:" + label)
    # Pandas can preserve ms/us input units; asi8 is in that native unit.
    dates = dates.tz_convert("UTC").as_unit("ns")
    if hourly and np.any(dates.asi8 % (HOUR_MS * 1_000_000)):
        raise ValueError("expression_panel_peer_clock:" + label)
    return dates


def _numbers(frame, column, pair, *, positive=False, nonnegative=False):
    if column not in frame:
        raise PanelInputUnavailable("expression_panel_column:" + pair + ":" + column)
    try:
        # Main retains the exchange decimals as strings. NumPy's float
        # conversion matches the archive loader's float(value); pandas'
        # numeric parser can round those same strings to another float.
        values = frame[column].to_numpy(dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError("expression_panel_numeric:" + pair + ":" + column) from exc
    # NaN explicitly represents unknown. Invalid known values are not repaired.
    if (np.isinf(values).any() or positive and np.any(values <= 0)
            or nonnegative and np.any(values < 0)):
        raise ValueError("expression_panel_invalid_value:" + pair + ":" + column)
    return values


def _frames(spec, frames):
    if not isinstance(frames, Mapping) or set(frames) - set(spec.pairs):
        raise ValueError("expression_panel_frame_pool")
    out = {}
    for pair in spec.pairs:
        frame = frames.get(pair)
        if frame is None or len(frame) == 0:
            out[pair] = None
            continue
        if not isinstance(frame, pd.DataFrame) or "date" not in frame:
            raise ValueError("expression_panel_frame:" + pair)
        dates = _date_index(frame["date"], pair)
        out[pair] = frame.copy(deep=False).set_axis(dates)
    return out


def _funding_arrays(spec, funding, grid, needed):
    """Explicit raw settled events + hourly coverage, never a resampled rate.

    funding[pair] = {"events": [(event_ms, rate, mark), ...],
                     "known": Series(bool, timezone-aware hourly index)}.
    The producer owns the coverage proof.  Missing coverage remains False.
    Duplicate raw times are retained because alpha_factory sums those events.
    This is signal evidence only; no funding-cost result is computed here.
    """
    result = []
    known = np.zeros((len(grid), len(spec.pairs)), dtype=bool)
    for j, pair in enumerate(spec.pairs):
        entry = None if funding is None else funding.get(pair)
        if entry is None:
            if needed:
                raise PanelInputUnavailable("expression_panel_raw_funding:" + pair)
            result.append((np.empty(0, np.int64), np.empty(0), np.empty(0)))
            continue
        if not isinstance(entry, Mapping) or set(entry) != {"events", "known"}:
            raise ValueError("expression_panel_funding_contract:" + pair)
        events = entry["events"]
        if not isinstance(events, (list, tuple)):
            raise ValueError("expression_panel_funding_events:" + pair)
        stamps, rates, marks = [], [], []
        for event in events:
            if len(event) != 3 or type(event[0]) is not int or event[0] < 0:
                raise ValueError("expression_panel_funding_event:" + pair)
            at, rate, mark = event
            if not np.isfinite(rate) or not np.isfinite(mark) or mark <= 0:
                raise ValueError("expression_panel_funding_value:" + pair)
            # All array evaluations use strict event time < their own row time.
            if at < int(grid[-1].value // 1_000_000):
                stamps.append(at); rates.append(float(rate)); marks.append(float(mark))
        order = np.argsort(stamps, kind="stable")
        result.append((np.asarray(stamps, np.int64)[order],
                       np.asarray(rates, float)[order], np.asarray(marks, float)[order]))
        coverage = entry["known"]
        if not isinstance(coverage, pd.Series):
            raise ValueError("expression_panel_funding_coverage:" + pair)
        dates = _date_index(coverage.index, pair + ":funding_coverage")
        if any(type(x) not in (bool, np.bool_) for x in coverage.to_numpy()):
            raise ValueError("expression_panel_funding_coverage_bool:" + pair)
        aligned = pd.Series(coverage.to_numpy(), index=dates).reindex(grid)
        known[:, j] = aligned.eq(True).to_numpy()
    # This synthetic current row is not a proven held-cost hour.
    known[-1, :] = False
    return result, known


def build_panel(spec, frames, decision_open_ms=None, *, funding=None):
    """Return existing A.Panel plus requested research rows, using closed OHLCV.

    Missing peers are retained as all-NaN columns in the frozen pair order.
    A frame's `volume` is base-asset volume. qvol = volume * close matches
    panel_from_pit.load exactly. Real quote_volume/count/taker_quote are required
    when the expression needs them; approximate substitutes are refused.
    """
    if not isinstance(spec, PanelSpec):
        spec = PanelSpec.from_mapping(spec)
    prepared = _frames(spec, frames)
    if decision_open_ms is None:
        decision_open_ms = sorted({int(at.value // 1_000_000)
                                  for frame in prepared.values() if frame is not None
                                  for at in frame.index})
    clocks = list(decision_open_ms)
    if not clocks:
        return None, np.empty(0, np.int64), prepared
    for value in clocks:
        _hour(value, "decision_candle_open_ms")
    if clocks != sorted(set(clocks)):
        raise ValueError("expression_panel_decision_clock")
    until = clocks[-1] + HOUR_MS
    first = min([clocks[0]] + [int(f.index[0].value // 1_000_000)
                              for f in prepared.values() if f is not None])
    ms = np.arange(first, until + HOUR_MS, HOUR_MS, dtype=np.int64)
    grid = pd.to_datetime(ms, unit="ms", utc=True)
    shape = len(ms), len(spec.pairs)
    opn, close, qvol = (np.full(shape, np.nan) for _ in range(3))
    fields = A.fields_of(A.parse(spec.expression))
    required = spec.input_columns
    extras = {name: np.full(shape, np.nan) for name in required}
    for j, pair in enumerate(spec.pairs):
        frame = prepared[pair]
        if frame is None:
            continue
        # Crop before validation, so corrupt future rows cannot change this
        # invocation's closed decision and no unclosed current row is consumed.
        frame = frame.loc[frame.index < grid[-1]]
        columns = {"close": _numbers(frame, "close", pair, positive=True),
                   "volume": _numbers(frame, "volume", pair, nonnegative=True)}
        for name in required:
            columns[name] = _numbers(frame, name, pair,
                                    positive=name in ("high", "low"),
                                    nonnegative=name not in ("high", "low"))
        aligned = pd.DataFrame(columns, index=frame.index).reindex(grid)
        close[:, j] = aligned["close"].to_numpy()
        qvol[:, j] = (aligned["volume"] * aligned["close"]).to_numpy()
        # Only history is populated. opn is deliberately not used for eligibility.
        if "open" in frame:
            opn[:, j] = pd.Series(_numbers(frame, "open", pair, positive=True),
                                  index=frame.index).reindex(grid).to_numpy()
        for name in required:
            extras[name][:, j] = aligned[name].to_numpy()
    events, known = _funding_arrays(spec, funding, grid, "funding_rate_last" in fields)
    panel = A.Panel(ms, opn, close, qvol, events, cost_known=known, extras=extras)
    rows = np.asarray([(at + HOUR_MS - first) // HOUR_MS for at in clocks], dtype=np.int64)
    return panel, rows, prepared


def evaluate_panel(spec, frames, decision_open_ms=None, *, funding=None):
    """Compute target points; phase is anchored to spec, never frame start.

    A missing peer does not disappear: scores[pair] is None and unavailable
    explains it. The original book may still select other peers if min_n holds.
    Empty selection is reported as NO_BOOK, not as a fictitious zero alpha.
    """
    if not isinstance(spec, PanelSpec):
        spec = PanelSpec.from_mapping(spec)
    panel, rows, _ = build_panel(spec, frames, decision_open_ms, funding=funding)
    if panel is None:
        return []
    scores = panel.eval(spec.expression)
    activity = V.eligible(np.ones_like(panel.opn), panel.qvol)
    result = []
    period = spec.rebalance_hours * HOUR_MS
    for r in rows:
        execute = int(panel.ms[r])
        terminal = execute == spec.last_execution_ms
        expired = spec.last_execution_ms is not None and execute > spec.last_execution_ms
        scheduled = (execute >= spec.first_execution_ms
                     and (execute - spec.first_execution_ms) % period == 0 and not expired)
        eligible = activity[r] & np.isfinite(scores[r])
        unavailable = {}
        for j, pair in enumerate(spec.pairs):
            if not activity[r, j]:
                unavailable[pair] = "PRIOR_24H_ACTIVITY_UNPROVEN"
            elif not np.isfinite(scores[r, j]):
                unavailable[pair] = "EXPRESSION_INPUT_UNAVAILABLE"
        selected = V.book(scores[r], activity[r], spec.quantile, spec.min_n) if scheduled else None
        if terminal:
            status, selected = "TERMINAL", None
        elif expired:
            status = "EXPIRED"
        elif not scheduled:
            status = "NOT_REBALANCE"
        elif r < spec.warmup_hours:
            status, selected = "WARMUP", None
        else:
            status = "READY" if selected is not None else "NO_BOOK"
        longs, shorts = selected if selected is not None else ([], [])
        result.append(dict(decision_candle_open_ms=execute - HOUR_MS,
                           executable_open_ms=execute, rebalance=bool(scheduled or terminal),
                           long=[spec.pairs[j] for j in longs], short=[spec.pairs[j] for j in shorts],
                           scores={pair: float(scores[r, j]) if np.isfinite(scores[r, j]) else None
                                   for j, pair in enumerate(spec.pairs)},
                           eligible=[pair for j, pair in enumerate(spec.pairs) if eligible[j]],
                           unavailable=unavailable, status=status))
    return result


def compare_frozen_book(points, frozen_points, pair_map=None):
    """Exact time/side comparison against an independently receipt-bound tape.

    Only requested tape clocks are compared. Identity, input hashes and the
    original execution-open equality proof belong to the caller/exporter.
    Scores are deliberately not imported from a tape to generate targets.
    """
    pair_map = pair_map or {}
    if not frozen_points:
        raise ValueError("expression_panel_empty_reference")
    actual = {p["decision_candle_open_ms"]: p for p in points}
    if len(actual) != len(points):
        raise ValueError("expression_panel_duplicate_actual_clock")
    if len({p["decision_candle_open_ms"] for p in frozen_points}) != len(frozen_points):
        raise ValueError("expression_panel_duplicate_reference_clock")
    mismatches = []
    for expected in frozen_points:
        at = expected["decision_candle_open_ms"]
        got = actual.get(at)
        wanted = {side: [pair_map.get(p, p) for p in expected[side]] for side in ("long", "short")}
        if (got is None or got["executable_open_ms"] != at + HOUR_MS
                or not got["rebalance"] or any(got[side] != wanted[side] for side in wanted)):
            mismatches.append(dict(decision_candle_open_ms=at, expected=wanted,
                                   actual=None if got is None else {k: got[k] for k in
                                           ("long", "short", "executable_open_ms", "rebalance", "status")}))
    return dict(status="PASS" if not mismatches else "FAIL",
                compared=len(frozen_points), mismatches=mismatches)


def render_strategy_bundle(source_root, spec, *, expected_git_blobs=None):
    """Build a single strategy.py from exact pinned source segments, without signing.

    producer.contract_v1 accepts only its four existing package members; the
    isolated strategy directory has no tools package. This builder embeds the
    actual operator/selection source, the pure core and the adapter. It does
    not reimplement operators, read keys, create a package, or install code.
    Native position_policy/admission still has to bind this new strategy type.

    The existing prefix-reduction numerical recursive defect is preserved and
    must be detected by the independent checker. Bundling cannot grant PASS.
    """
    import ast
    from dataclasses import asdict
    import hashlib
    from pathlib import Path

    if not isinstance(spec, PanelSpec):
        spec = PanelSpec.from_mapping(spec)
    root = Path(source_root)
    expected = expected_git_blobs or {
        "tools/alpha_factory.py": "f7b5282f2d44d3e37b25173dedea701d178d9f65",
        "tools/vec_panel_screen.py": "1ff370fb97b4bc137cc091e9cdf829a35ed7e5c2",
        "tools/panel_from_pit.py": "60e40abc8722ba70f8e7af5dd886378cb78d714e",
    }
    source, pins = {}, {}
    for name in ("tools/alpha_factory.py", "tools/vec_panel_screen.py", "tools/panel_from_pit.py"):
        raw = (root / name).read_bytes()
        blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        if blob != expected.get(name):
            raise ValueError("expression_bundle_source_changed:" + name)
        source[name] = raw.decode("utf-8")
        pins[name] = dict(git_blob=blob, sha256=hashlib.sha256(raw).hexdigest())

    def source_segment(text, node):
        # get_source_segment omits decorators; preserve them for dataclasses.
        start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
        return "\n".join(text.splitlines()[start - 1:node.end_lineno])

    def select(text, names):
        found, segments = set(), []
        for node in ast.parse(text).body:
            labels = ({node.name} if isinstance(node, (ast.FunctionDef, ast.ClassDef)) else
                      {t.id for t in node.targets if isinstance(t, ast.Name)}
                      if isinstance(node, ast.Assign) else set())
            chosen = labels.intersection(names)
            if chosen:
                found.update(chosen)
                segments.append(source_segment(text, node))
        if found != names:
            raise ValueError("expression_bundle_missing_source:" + ",".join(sorted(names - found)))
        return "\n\n".join(segments) + "\n"

    alpha_names = {
        "_csum", "_ref", "_bad", "_moments", "cs_rank", "ts_mean", "ts_std", "delta", "ts_rank", "ts_corr",
        "Op", "OPS", "_lag_ret", "_prev", "_f_log_qvol", "_f_funding_last", "_f_rvol", "_f_hl",
        "_bar_quote", "_f_taker_imb", "_f_trade_size", "_f_trades", "Field", "FIELDS", "EXTRAS", "INPUTS",
        "BASE_FIELDS", "EXTRA_FIELDS", "_text", "parse", "_is", "_canon", "canonical", "depth", "lookback",
        "fields_of", "_extras", "Panel", "TOL", "HOUR",
    }
    alpha = select(source["tools/alpha_factory.py"], alpha_names)
    vector = select(source["tools/vec_panel_screen.py"], {"HOUR", "eligible", "book"})
    extras = select(source["tools/panel_from_pit.py"], {"extras_problem"})
    own = Path(__file__).resolve()
    core = own.read_text()
    strategy_path = own.parents[1] / "producer" / "expression_panel_strategy.py"
    adapter = strategy_path.read_text()
    for name, raw in (("tools/expression_panel.py", core.encode()),
                      ("producer/expression_panel_strategy.py", adapter.encode())):
        pins[name] = dict(sha256=hashlib.sha256(raw).hexdigest())

    def strip(text, exclude):
        return "\n\n".join(source_segment(text, node) for node in ast.parse(text).body
                             if not exclude(node)) + "\n"

    core = strip(core, lambda n:
                 isinstance(n, ast.FunctionDef) and n.name in ("render_strategy_bundle", "_main")
                 or isinstance(n, ast.If) and isinstance(n.test, ast.Compare)
                    and isinstance(n.test.left, ast.Name) and n.test.left.id == "__name__"
                 or isinstance(n, ast.Try) and any(isinstance(k, ast.ImportFrom)
                    and k.module == "tools" for k in ast.walk(n)))
    adapter = strip(adapter, lambda n:
                    isinstance(n, ast.ImportFrom) and n.module in ("tools.expression_panel", "__future__"))
    # Private module names avoid shadowing any real repository or engine module.
    identity = hashlib.sha256((alpha + vector + extras + core + repr(asdict(spec))).encode()).hexdigest()[:16]
    header = "\n".join([
        '"""Generated from pinned source; no signature, admission or qualification is granted."""',
        "import builtins as _qf_builtins", "import sys as _qf_sys", "import types as _qf_types",
        "import re as _qf_re", "from collections import OrderedDict as _qf_od, namedtuple as _qf_nt",
        "import numpy as _qf_np", "EXPRESSION_BUNDLE_SOURCE_PINS = " + repr(pins),
        "_qf_vector = _qf_types.ModuleType('_qf_vector_" + identity + "')",
        "_qf_vector.__dict__['np'] = _qf_np",
        "exec(" + repr(vector) + ", _qf_vector.__dict__)",
        "_qf_extra = _qf_types.ModuleType('_qf_extra_" + identity + "')",
        "_qf_extra.__dict__['np'] = _qf_np",
        "exec(" + repr(extras) + ", _qf_extra.__dict__)",
        "def _qf_alpha_import(name, globals=None, locals=None, fromlist=(), level=0):",
        "    if name == 'panel_from_pit' and level == 0: return _qf_extra",
        "    return _qf_builtins.__import__(name, globals, locals, fromlist, level)",
        "_qf_alpha = _qf_types.ModuleType('_qf_alpha_" + identity + "')",
        "_qf_alpha.__dict__.update(np=_qf_np, re=_qf_re, OrderedDict=_qf_od, namedtuple=_qf_nt, V=_qf_vector)",
        "_qf_alpha.__dict__['__builtins__'] = dict(vars(_qf_builtins), __import__=_qf_alpha_import)",
        "exec(" + repr(alpha) + ", _qf_alpha.__dict__)",
        "_qf_core = _qf_types.ModuleType('_qf_expression_" + identity + "')",
        "_qf_sys.modules[_qf_core.__name__] = _qf_core",
        "_qf_core.__dict__['A'] = _qf_alpha",
        "exec(" + repr(core) + ", _qf_core.__dict__)",
        "HOUR_MS, PanelSpec, evaluate_panel = _qf_core.HOUR_MS, _qf_core.PanelSpec, _qf_core.evaluate_panel",
    ]) + "\n\n"
    rendered = header + adapter + "\nQFExpressionPanel.panel_specification = " + repr(asdict(spec)) + "\n"
    compile(rendered, "strategy.py", "exec")
    return rendered


def _main():
    """Build only; no signer, network, intake or production launcher is called."""
    import argparse
    import hashlib
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Build a pinned single-file expression strategy prototype")
    parser.add_argument("--source-root", required=True, help="frozen repository checkout")
    parser.add_argument("--spec", required=True, help="JSON PanelSpec from the independently checked candidate")
    parser.add_argument("--output", required=True, help="new strategy.py path; existing files are refused")
    args = parser.parse_args()
    spec = PanelSpec.from_mapping(json.loads(Path(args.spec).read_text()))
    raw = render_strategy_bundle(args.source_root, spec).encode()
    target = Path(args.output)
    with target.open("xb") as stream:
        stream.write(raw)
    print(json.dumps(dict(status="BUILT_NOT_ADMITTED", path=str(target.resolve()), bytes=len(raw),
                          sha256=hashlib.sha256(raw).hexdigest()), sort_keys=True))


if __name__ == "__main__":
    _main()
