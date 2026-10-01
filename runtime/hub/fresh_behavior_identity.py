"""Additive fresh-admission identity, never a frozen-request identity.

Call only on DSLs accepted by the existing validator. Compare only within the
caller's governed observed-history scope. This is structural signal behavior,
not sample equivalence, economic independence, or authorization to rerun.
"""
import copy
import hashlib
import json
import math


SCHEMA = "fresh_admission_behavior_v1"
ARITHMETIC_SCHEMA = "fresh_admission_behavior_v2_arithmetic"
ANNOTATIONS = {"description", "label", "title", "builder_translation_contract_sha256"}
TRANSFORM_KEYS = {
    "abs": {"op"}, "clip": {"op", "lower", "upper"},
    "difference": {"op", "periods"}, "pct_change": {"op", "periods"},
    "log": {"op", "floor"}, "multiply": {"op", "feature", "value"},
    "rolling_mean": {"op", "window", "min_periods", "baseline_lag"},
    "rolling_std": {"op", "window", "min_periods", "baseline_lag"},
    "rolling_z": {"op", "window", "min_periods", "baseline_lag"},
}


def _clean(value):
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items() if k not in ANNOTATIONS}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("behavior_nonfinite_contract_number")
        if value.is_integer():
            return int(value)
    return value


def _key(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _only(node, keys):
    if set(node) - keys:
        raise ValueError("behavior_unsupported_fields:" + ",".join(sorted(set(node) - keys)))


def _condition(node, aliases):
    if node is None:
        return None
    op = node["op"]
    if op in {"all", "any"}:
        _only(node, {"op", "args"})
        args = []
        for child in node["args"]:
            child = _condition(child, aliases)
            args.extend(child["args"] if child.get("op") == op else [child])
        if not args:
            raise ValueError("behavior_empty_boolean")
        if op == "all":
            # A one-sided comparison accepts one infinity. Only equality or
            # finite lower AND upper bounds on the same series imply finite.
            lower, upper, equal = set(), set(), set()
            for child in args:
                kind, feature = child["op"], child.get("feature")
                if kind in {"eq", "gt", "gte", "lt", "lte"}:
                    if not math.isfinite(float(child["value"])):
                        raise ValueError("behavior_nonfinite_threshold")
                    if kind == "eq":
                        equal.add(feature)
                    elif kind in {"gt", "gte"}:
                        lower.add(feature)
                    else:
                        upper.add(feature)
            implied = equal | (lower & upper)
            args = [c for c in args if not (c["op"] == "is_finite" and c["feature"] in implied)]
        args = sorted({_key(c): c for c in args}.values(), key=_key)
        return args[0] if len(args) == 1 else {"op": op, "args": args}
    if op in {"not", "fresh_true"}:
        _only(node, {"op", "arg"})
        return {"op": op, "arg": _condition(node["arg"], aliases)}
    if op not in {"eq", "gt", "gte", "lt", "lte", "is_finite"}:
        raise ValueError("behavior_unsupported_condition:" + op)
    _only(node, {"op", "feature"} if op == "is_finite" else {"op", "feature", "value"})
    return {**node, "feature": aliases[node["feature"]]}


def behavior_dsl(contract):
    """Canonicalize prior aliases/dead arithmetic without touching legacy DSL.

    External source dependencies and runtime declarations remain even for dead
    features: unused sidecars can still raise in populate_indicators. Unknown
    feature operations and dataframe-column shadowing decline normalization.
    """
    value = _clean(copy.deepcopy(contract))
    version = value.get("schema_version")
    if version not in {
        "deterministic_hypothesis_dsl_v1", "deterministic_hypothesis_dsl_v2", "deterministic_hypothesis_dsl_v3"
    }:
        raise ValueError("behavior_unsupported_dsl_version")
    rows = value.pop("features")
    if not 1 <= len(rows) <= 128:
        raise ValueError("behavior_feature_bound")
    raw_columns = {"open", "high", "low", "close", "volume", "date"}
    raw_columns.update(r["source"]["column"] for r in rows if "column" in r["source"])
    if any(r["name"] in raw_columns for r in rows):
        raise ValueError("behavior_dataframe_shadowing")
    nodes, aliases, sources = {}, {}, {}
    transform_keys = dict(TRANSFORM_KEYS)
    if version == "deterministic_hypothesis_dsl_v3":
        transform_keys.update({"add": {"op", "feature", "value"},
            "subtract": {"op", "feature", "value"},
            "divide": {"op", "feature", "value", "zero_denominator_policy"}})

    def intern(node):
        identity = _key(node)
        nodes[identity] = node
        return identity

    for row in rows:
        _only(row, {"name", "source", "transforms"})
        if row["name"] in aliases:
            raise ValueError("behavior_duplicate_feature")
        source = row["source"]
        if source["kind"] == "feature":
            _only(source, {"kind", "feature"})
            expression = aliases[source["feature"]]
        else:
            kind = source["kind"]
            if kind not in {"candle", "informative", "sidecar"}:
                raise ValueError("behavior_unsupported_source")
            _only(source, {"kind", "lag_buckets", "field" if kind == "sidecar" else "column"})
            expression = intern({"source": source})
            sources[expression] = source
        for transform in row.get("transforms") or []:
            t = dict(transform)
            op = t["op"]
            if op not in transform_keys:
                raise ValueError("behavior_unsupported_transform:" + op)
            _only(t, transform_keys[op])
            if op.startswith("rolling_"):
                t.setdefault("min_periods", t["window"])
                t.setdefault("baseline_lag", 1 if op == "rolling_z" else 0)
            elif op == "log":
                t.setdefault("floor", 1e-12)
            elif op == "clip":
                t.setdefault("lower", None)
                t.setdefault("upper", None)
            if op == "multiply" and t.get("feature"):
                if "value" in t:
                    raise ValueError("behavior_ambiguous_multiply")
                t["feature"] = aliases[t["feature"]]
            if op in {"add", "subtract", "divide"}:
                if op == "divide" and t.get("zero_denominator_policy") != "propagate_missing_no_fill":
                    raise ValueError("behavior_division_policy")
                if ("feature" in t) == ("value" in t):
                    raise ValueError("behavior_ambiguous_arithmetic_operand")
                if "feature" in t:
                    if t["feature"] not in aliases:
                        raise ValueError("behavior_arithmetic_feature_not_prior")
                    t["feature"] = aliases[t["feature"]]
                elif type(t["value"]) not in {int, float} or not math.isfinite(t["value"]):
                    raise ValueError("behavior_nonfinite_arithmetic_operand")
            expression = intern({"input": expression, "transform": t})
        aliases[row["name"]] = expression
    signals = {k: _condition(v, aliases) for k, v in value.pop("signals").items()}
    live = set()

    def visit_expression(identity):
        if identity in live:
            return
        live.add(identity)
        node = nodes[identity]
        if "input" in node:
            visit_expression(node["input"])
            other = node["transform"].get("feature")
            if other:
                visit_expression(other)

    def visit_condition(node):
        if not isinstance(node, dict):
            return
        if "feature" in node:
            visit_expression(node["feature"])
        for child in node.get("args", []):
            visit_condition(child)
        if "arg" in node:
            visit_condition(node["arg"])

    for condition in signals.values():
        visit_condition(condition)
    has_arithmetic = any(nodes[k].get("transform", {}).get("op") in {"add", "subtract", "divide"}
                         for k in live)
    if version == "deterministic_hypothesis_dsl_v3" and not has_arithmetic:
        # Dead arithmetic cannot make an old live signal into a new behavior.
        value["schema_version"] = "deterministic_hypothesis_dsl_v2"
    return {"behavior_schema": (ARITHMETIC_SCHEMA if has_arithmetic else SCHEMA),
            "contract": value, "signals": signals,
            "expressions": {k: nodes[k] for k in sorted(live)},
            "source_dependencies": [sources[k] for k in sorted(sources)]}


def fresh_duplicate(contract, observed_behavior_keys, *, visible_publication):
    """Caller supplies authenticated publication status and observed-only keys."""
    if type(visible_publication) is not bool:
        raise ValueError("behavior_publication_state_required")
    if visible_publication:
        return False
    return _key(behavior_dsl(contract)) in observed_behavior_keys
