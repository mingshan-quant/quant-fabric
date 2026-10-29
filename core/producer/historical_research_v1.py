"""Bounded R41 historical research plan helpers, never a scheduler or writer.

This candidate is inactive until Main binds actual source/data/review receipts.
The existing loop owns locking, reservations, execution and recovery. Old study
and its two-UTC-day input wait are unchanged. No trading or network code.
"""
from __future__ import annotations

import ast
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import re

PAIRS = ("BTC/USDT:USDT", "ETH/USDT:USDT", "BNB/USDT:USDT")
FAMILIES = ("trend", "mean_reversion", "breakout")
HEX = re.compile(r"[0-9a-f]{64}")
IS_RANGE = "20250601-20260228"
OLD_OOS = "20260301-20260731"
FOLDS = (
    ("20250601-20250901", "20250901-20251001"),
    ("20250601-20251001", "20251001-20251101"),
    ("20250601-20251101", "20251101-20251201"),
    ("20250601-20251201", "20251201-20260101"),
    ("20250601-20260101", "20260101-20260228"),
)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(value if isinstance(value, bytes) else canonical(value)).hexdigest()


def _interval(value):
    if type(value) is not str or not re.fullmatch(r"\d{8}-\d{8}", value):
        raise ValueError("history_interval")
    a, b = [datetime.strptime(x, "%Y%m%d").replace(tzinfo=timezone.utc)
            for x in value.split("-")]
    if a >= b:
        raise ValueError("history_interval")
    return a, b


def folds(interval=IS_RANGE):
    """Five chronological expanding-origin historical validation folds.

    These intervals were already observable historical IS. They are not claimed
    pristine OOS or new forward data; frozen parameters do not adapt per fold.
    """
    if interval != IS_RANGE:
        raise ValueError("history_range_not_preregistered")
    start, end = _interval(interval)
    result, last = [], None
    for train, validation in FOLDS:
        ta, tb = _interval(train)
        va, vb = _interval(validation)
        if not (ta == start and ta < tb == va < vb <= end):
            raise ValueError("history_fold_leakage")
        if last is not None and va != last:
            raise ValueError("history_fold_gap_or_overlap")
        result.append({"train_interval": train, "validation_interval": validation,
                       "parameter_fit": "NONE_FROZEN_MECHANISM"})
        last = vb
    if len(result) != 5 or last != end:
        raise ValueError("history_fold_coverage")
    return result


def source_semantic_hash(text):
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            node.name = "FrozenStrategy"
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (node.body and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)):
                node.body = node.body[1:]
    return digest(ast.dump(tree, annotate_fields=True, include_attributes=False).encode())


def mechanism_semantic_hash(text):
    """Warmup-only changes are evaluation changes, never a new mechanism."""
    tree = ast.parse(text)
    for klass in [n for n in tree.body if isinstance(n, ast.ClassDef)]:
        for node in klass.body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "startup_candle_count" for t in node.targets):
                node.value = ast.Constant(value=0)
    return source_semantic_hash(ast.unparse(ast.fix_missing_locations(tree)))


def frozen_row(family):
    row = {"param_id": {"trend": "P1", "mean_reversion": "MR1", "breakout": "BO1"}[family],
           "ema_fast": {"trend": 8, "mean_reversion": 30, "breakout": 20}[family],
           "ema_slow": {"trend": 24, "mean_reversion": 55, "breakout": 10}[family],
           "minimal_roi": {"trend": "0.015", "mean_reversion": "0.015", "breakout": "0.020"}[family],
           "stoploss": {"trend": "-0.030", "mean_reversion": "-0.030", "breakout": "-0.035"}[family]}
    return row


def gate_variants(family):
    """Predeclared comparisons, never selected using outcome or OOS."""
    if family == "trend":
        return ({"gate": "NONE"}, {"gate": "ADX_MIN", "adx_period": 14, "threshold": 20},
                {"gate": "ADX_MIN", "adx_period": 14, "threshold": 25},
                {"gate": "ADX_MIN", "adx_period": 14, "threshold": 30})
    if family == "mean_reversion":
        return ({"gate": "NONE"}, {"gate": "ADX_MAX", "adx_period": 14, "threshold": 15},
                {"gate": "ADX_MAX", "adx_period": 14, "threshold": 20},
                {"gate": "ADX_MAX", "adx_period": 14, "threshold": 25})
    if family == "breakout":
        return ({"gate": "NONE"}, {"gate": "VOLUME_RATIO_MIN", "volume_period": 20, "ratio_milli": 1250},
                {"gate": "VOLUME_RATIO_MIN", "volume_period": 20, "ratio_milli": 1500},
                {"gate": "VOLUME_RATIO_MIN", "volume_period": 20, "ratio_milli": 1750})
    raise ValueError("history_family")


def render_gated_strategy(base_source, family, gate):
    """Add an entry eligibility filter to existing frozen source via AST.

    Existing exit logic/ROI/stoploss remain untouched. All arms share frozen
    240-candle startup. Indicators use current
    and prior closed rows only; later lookahead/recursive analysis remains a
    qualification requirement, not something this syntax helper can certify.
    """
    if gate not in gate_variants(family):
        raise ValueError("history_gate_not_frozen")
    tree = ast.parse(base_source)
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    if len(classes) != 1:
        raise ValueError("history_strategy_class")
    klass = classes[0]
    startup = [n for n in klass.body if isinstance(n, ast.Assign)
               and any(isinstance(t, ast.Name) and t.id == "startup_candle_count" for t in n.targets)]
    if len(startup) != 1:
        raise ValueError("history_strategy_preheat")
    startup[0].value = ast.Constant(value=240)
    if gate["gate"] == "NONE":
        ast.fix_missing_locations(tree)
        return ast.unparse(tree) + "\n"
    functions = {n.name: n for n in klass.body if isinstance(n, ast.FunctionDef)}
    if not {"populate_indicators", "populate_entry_trend"} <= functions.keys():
        raise ValueError("history_strategy_methods")
    indicators, entry = functions["populate_indicators"], functions["populate_entry_trend"]
    if not isinstance(indicators.body[-1], ast.Return) or not isinstance(entry.body[-1], ast.Return):
        raise ValueError("history_strategy_return")
    if gate["gate"].startswith("ADX_"):
        # An explicitly aliased import avoids assuming the old family imported talib.
        position = 1 if (tree.body and isinstance(tree.body[0], ast.Expr)
                         and isinstance(tree.body[0].value, ast.Constant)
                         and isinstance(tree.body[0].value.value, str)) else 0
        tree.body.insert(position, ast.ImportFrom(module="talib", names=[ast.alias(name="abstract", asname="qf_history_ta")], level=0))
        text = 'dataframe["qf_history_adx"] = qf_history_ta.ADX(dataframe, timeperiod=14)'
        operator = ">=" if gate["gate"] == "ADX_MIN" else "<="
        expression = 'dataframe["qf_history_adx"] ' + operator + ' ' + str(gate["threshold"])
    else:
        text = 'dataframe["qf_history_volume_mean"] = dataframe["volume"].rolling(20, min_periods=20).mean()'
        expression = '(dataframe["qf_history_volume_mean"] > 0) & (dataframe["volume"] * 1000 >= dataframe["qf_history_volume_mean"] * ' + str(gate["ratio_milli"]) + ')'
    indicators.body[-1:-1] = ast.parse(text).body
    entry.body[-1:-1] = ast.parse('dataframe.loc[~(' + expression + ').fillna(False), "enter_long"] = 0').body
    # 1h indicators remain closed-candle driven; no future shifts are introduced.
    ast.fix_missing_locations(tree)
    result = ast.unparse(tree) + "\n"
    compile(result, "<r41-frozen-history>", "exec", ast.PyCF_ONLY_AST)
    return result


def validate_data_binding(binding, pair):
    """Caller supplies locally measured data, never inferred from a pathname.

    The interval hash must cover the exact IS+preheat rows, not an appendable
    whole file's new tail. Missing market/mark/funding coverage blocks that pair.
    """
    if type(binding) is not dict or binding.get("pair") != pair or binding.get("timeframe") != "1h":
        raise ValueError("history_data_identity")
    if binding.get("interval") != IS_RANGE or binding.get("preheat_hours") != 240:
        raise ValueError("history_data_interval")
    for kind in ("futures", "mark", "funding_rate"):
        row = binding.get(kind)
        if (type(row) is not dict or type(row.get("interval_sha256")) is not str
                or not HEX.fullmatch(row["interval_sha256"])
                or type(row.get("rows")) is not int or row["rows"] < 1
                or row.get("complete") is not True or row.get("closed") is not True
                or row.get("fabricated") is not False):
            raise ValueError("history_data_coverage_" + kind)
    return binding


def question_key(pair, family, strategy_semantic_sha256, costs_sha256):
    """Identity excludes alias/time/plan labels and append-only data-file tails.

    Fixed evaluation protocol is part of the question: five-fold validation is
    additional information to legacy two-fold output, not a new unseen holdout.
    Existing matching stage artifacts may be reused only after full binding QA.
    """
    return digest({"pair": pair, "family": family, "timeframe": "1h", "interval": IS_RANGE,
                   "strategy_semantic_sha256": strategy_semantic_sha256,
                   "costs_sha256": costs_sha256, "evaluation_protocol": "R41-fixed-five-expanding-folds-v1"})


def candidate_identity_key(pair, strategy_semantic_sha256):
    """Alias/stage/date/cost changes cannot manufacture a new strategy candidate."""
    return digest({"pair": pair, "strategy_semantic_sha256": strategy_semantic_sha256})


def candidate_specs(data_by_pair, costs, engine_version, render, seen_questions=(),
                    seen_candidate_keys=()):
    """Pure plan builder; Main supplies original S.render, no writes or dispatch.

    Pair omissions are explicit bounded waits. Candidate inventory is at most
    36 arms (one control plus three fixed gates/family/pair), in round robin.
    A legal BTC-only dataset can supply nine mechanism arms and three controls;
    controls never count as new candidates. Actual old trial identity can reduce
    this count, so neither novelty nor live availability is presumed here.
    """
    if engine_version != "2026.9":
        raise ValueError("history_engine_not_frozen")
    if type(costs) is not dict or not costs:
        raise ValueError("history_costs_required")
    # Preserve caller's complete original cost object, including honest unknowns.
    costs = deepcopy(costs)
    cost_hash, seen, out, waits = digest(costs), set(seen_questions), [], []
    previous_candidates = set(seen_candidate_keys)
    for pair in PAIRS:
        if pair not in data_by_pair:
            waits.append({"pair": pair, "reason": "HISTORICAL_DATA_IDENTITY_NOT_BOUND"})
            continue
        data = validate_data_binding(data_by_pair[pair], pair)
        for index in range(4):
            for family in FAMILIES:
                gate = gate_variants(family)[index]
                param = "R41H" + pair.split("/")[0] + {"trend": "T", "mean_reversion": "M", "breakout": "B"}[family] + str(index)
                source = render_gated_strategy(render(frozen_row(family), param), family, gate)
                semantic = source_semantic_hash(source)
                key = question_key(pair, family, semantic, cost_hash)
                mechanism = mechanism_semantic_hash(source)
                candidate_key = candidate_identity_key(pair, mechanism)
                if key in seen:
                    continue
                seen.add(key)
                identity = {"protocol": "R41-history-v1", "question_key": key, "pair": pair,
                            "candidate_identity_key": candidate_key,
                            "candidate_previously_seen": candidate_key in previous_candidates,
                            "timeframe": "1h", "family": family, "gate": gate,
                            "arm_role": "CONTROL" if index == 0 else "MECHANISM",
                            "strategy_semantic_sha256": semantic, "data_binding": data,
                            "mechanism_semantic_sha256": mechanism,
                            "costs": costs, "engine_version": engine_version,
                            "folds": folds(), "old_oos_excluded": OLD_OOS,
                            "economic_qualification": "NOT_EVALUATED"}
                out.append({"candidate_hash": digest(identity), "question_key": key,
                            "candidate_identity_key": candidate_key,
                            "counts_as_new_candidate": index != 0 and candidate_key not in previous_candidates,
                            "identity": identity, "param_id": param, "source": source,
                            "source_sha256": digest(source.encode()), "stage": "HISTORICAL_IS",
                            "timerange": IS_RANGE, "qualification": "NOT_EVALUATED"})
    return {"candidates": out, "waits": waits, "max_candidates": 36,
            "old_branch_unchanged": True, "engine_version": engine_version,
            "costs_sha256": cost_hash, "new_forward_data": False}
