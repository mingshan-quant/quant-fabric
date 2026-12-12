"""Finite, typed research candidate generation; no execution or ledger writes.

The caller supplies frozen inputs and the original trial journal or its flat
identity export, including failures. A page is a proposal, never a registration/result.
Pagination state retains emitted IDs only within the frozen finite batch budget.
Structural normalization is not a claim of signal independence or full algebraic
equivalence. Runtime data visibility must still be checked by the evaluator.
"""

from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import re


def example_spec():
    """Illustrative input, not an approved or data-ready campaign."""
    return {
        "schema": "research_generator/v1", "campaign_id": "example", "revision": 1,
        "grammar_version": "typed_expression/v1", "source_cutoff": "2026-11-20T00:00:00Z",
        "data_snapshot": {"sha256": "a" * 64, "bar_duration": "1h",
                          "available_start": "2026-09-01T00:00:00Z",
                          "available_end": "2026-11-20T00:00:00Z", "source_ref": "EXAMPLE_ONLY"},
        "evaluator": {"version": "example/v1", "sha256": "b" * 64},
        "costs": {"commission_bps": 7, "commission_multiplier": 2,
                  "slippage_bps": 1, "funding": "actual_signed"},
        "selection": {"minimum_trades": 30, "maximum_survivors": 20,
                      "metric": "development_net_after_costs", "positive_net_required": True},
        "split": {"windows": [{"start": "2026-10-01T00:00:00Z", "end": "2026-10-15T00:00:00Z"}],
                  "purge": "1d", "embargo": "1d"},
        "universe_rule": {"exchange": "binance_usdm", "market": "perpetual",
                          "quote": "USDT", "include_delisted": True},
        "bounds": {"max_ast_nodes": 100, "max_ast_depth": 12, "max_lookback": "30d"},
        "compute_budget": {"max_scanned_candidates": 10000, "max_emitted_candidates": 1000},
        "decision_delay": "1s", "observation_clocks": ["1h"],
        "holding_rules": [{"kind": "elapsed_duration", "duration": "6h", "label_window": "6h",
                           "expiry_policy": "censor", "unfilled_exit_policy": "unresolved"}],
        "families": [{"family_id": "past_return_continuation", "source_ref": "EXAMPLE_ONLY",
                      "expression": {"op": "gt", "args": [
                          {"op": "past_return", "args": [{"op": "field", "name": "close"}],
                           "duration": {"param": "lookback"}},
                          {"op": "const", "type": "ratio", "value": 0}]},
                      "parameter_grid": {"lookback": ["6h", "1d"]}, "baseline": "flat"}]
    }


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _hash(value):
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("expected a finite number")
    return int(value) if int(value) == value else value


def _positive_int(value, name):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(name + " must be a positive integer")
    return value


def _seconds(value):
    if not isinstance(value, str):
        raise ValueError("duration must carry a unit: 5m, 1h, 1d")
    match = re.fullmatch(r"([1-9][0-9]*)(s|m|h|d|w)", value)
    if not match:
        raise ValueError("duration must be positive, integral and unit-bearing")
    return int(match[1]) * {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}[match[2]]


def _time(value):
    if not isinstance(value, str):
        raise ValueError("timestamp must be an ISO string with a timezone")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("invalid ISO timestamp: " + value) from error
    if parsed.tzinfo is None:
        raise ValueError("timestamp requires a timezone")
    return parsed.astimezone(timezone.utc)


def _iso(value):
    return value.isoformat().replace("+00:00", "Z")


def _sha(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", value):
        raise ValueError("frozen content requires a SHA256 digest")
    return value.lower()


def _refs(value):
    if isinstance(value, dict):
        if set(value) == {"param"}:
            return {value["param"]}
        if value.get("op") == "param":
            return {value["name"]}
        return set().union(*(_refs(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_refs(v) for v in value))
    return set()


def _resolve(value, parameters):
    if isinstance(value, dict):
        if set(value) == {"param"}:
            return parameters[value["param"]]
        if value.get("op") == "param":
            return {"op": "const", "type": value["type"], "value": parameters[value["name"]]}
        return {k: _resolve(v, parameters) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve(v, parameters) for v in value]
    return value


_FIELD_TYPES = {**{k: "price" for k in ("open", "high", "low", "close", "mark", "index")},
                "volume": "quantity", "open_interest": "quantity", "funding_rate": "ratio"}
_ALIASES = {"subtract": "sub", "multiply": "mul", "safe_divide": "safe_div",
            "rank": "rank_at_same_time", "cross": "cross_above"}


def _expression(node, bounds, clock, depth=1, count=None):
    """Return canonical AST, value type, past dependency seconds and xs flag."""
    count = [0] if count is None else count
    count[0] += 1
    if count[0] > bounds["max_ast_nodes"] or depth > bounds["max_ast_depth"]:
        raise ValueError("expression exceeds frozen AST bounds")
    if not isinstance(node, dict):
        raise ValueError("expression must be a typed AST object")
    op = _ALIASES.get(node.get("op"), node.get("op"))
    if op == "field":
        if set(node) != {"op", "name"} or node.get("name") not in _FIELD_TYPES:
            raise ValueError("unsupported observed field or field attribute")
        return {"op": op, "name": node["name"]}, _FIELD_TYPES[node["name"]], 0, False
    if op == "const":
        if set(node) != {"op", "type", "value"} or node["type"] not in {"price", "ratio", "quantity", "time", "bool"}:
            raise ValueError("unsupported typed constant")
        if node["type"] == "bool":
            if not isinstance(node["value"], bool):
                raise ValueError("boolean constant requires bool")
            value = node["value"]
        else:
            value = _number(node["value"])
        return {"op": op, "type": node["type"], "value": value}, node["type"], 0, False
    unary = {"lag", "rolling_mean", "rolling_std", "rolling_min", "rolling_max", "past_return", "ts_zscore"}
    xs = {"xs_zscore", "rank_at_same_time"}
    binary = {"add", "sub", "mul", "safe_div", "gt", "gte", "lt", "lte", "eq", "cross_above", "cross_below"}
    if op not in unary | xs | binary:
        raise ValueError("unsupported expression operator: " + str(op))
    allowed = {"op", "args"} | ({"duration"} if op in unary else {"scope"} if op in xs else set())
    if set(node) != allowed or not isinstance(node.get("args"), list) or len(node["args"]) != (2 if op in binary else 1):
        raise ValueError("wrong expression arguments for " + op)
    children = [_expression(v, bounds, clock, depth + 1, count) for v in node["args"]]
    args, kinds = [v[0] for v in children], [v[1] for v in children]
    lookback, cross_sectional = max(v[2] for v in children), any(v[3] for v in children)
    result = {"op": op, "args": args}
    kind = kinds[0]
    if op in unary:
        duration = _seconds(node["duration"])
        if duration < clock or duration % clock:
            raise ValueError("past window must be a positive observation-clock multiple")
        if op != "lag" and kind == "bool":
            raise ValueError("rolling operators require numeric input")
        if op == "past_return" and kind != "price":
            raise ValueError("past_return requires price input")
        if op in {"past_return", "ts_zscore"}:
            kind = "ratio"
        lookback += duration
        result["duration_seconds"] = duration
    elif op in xs:
        if node["scope"] != "full_point_in_time_universe" or kind == "bool":
            raise ValueError("cross-sectional operators require numeric input and the full PIT universe")
        result["scope"] = node["scope"]
        cross_sectional, kind = True, "ratio"
    elif op in {"add", "sub", "gt", "gte", "lt", "lte", "eq", "cross_above", "cross_below"}:
        if kinds[0] != kinds[1] or (kind == "bool" and op != "eq"):
            raise ValueError("incompatible operand types for " + op)
        if op not in {"add", "sub"}:
            kind = "bool"
        if op.startswith("cross_"):
            lookback += clock
    elif op == "mul":
        if "ratio" not in kinds or "bool" in kinds:
            raise ValueError("multiply supports a numeric value times a ratio")
        kind = kinds[1] if kinds[0] == "ratio" else kinds[0]
    elif op == "safe_div":
        if "bool" in kinds or (kinds[0] != kinds[1] and kinds[1] != "ratio"):
            raise ValueError("incompatible operand types for safe_div")
        kind = "ratio" if kinds[0] == kinds[1] else kinds[0]
        result["zero_policy"] = "unresolved"
    if op in {"add", "mul", "eq"}:
        result["args"] = sorted(args, key=_json)
    if lookback > bounds["max_lookback_seconds"]:
        raise ValueError("expression exceeds frozen past lookback")
    return result, kind, lookback, cross_sectional


def _holding(value, bounds, clock):
    kind = value.get("kind")
    extra = {"elapsed_duration": {"duration"}, "signal_reversal": set(),
             "event_exit": {"expression"}, "stop": {"loss_fraction"}}
    common = {"kind", "label_window", "expiry_policy", "unfilled_exit_policy"}
    if kind not in extra or set(value) != common | extra[kind]:
        raise ValueError("unsupported or incomplete holding rule")
    if value["expiry_policy"] != "censor" or value["unfilled_exit_policy"] not in {"unresolved", "censor"}:
        raise ValueError("unknown terminal exits must remain censored/unresolved")
    label = _seconds(value["label_window"])
    result = {"kind": kind, "label_window_seconds": label, "expiry_policy": "censor",
              "unfilled_exit_policy": value["unfilled_exit_policy"]}
    lookback, xs = 0, False
    if kind == "elapsed_duration":
        result["duration_seconds"] = _seconds(value["duration"])
        if result["duration_seconds"] > label:
            raise ValueError("holding duration exceeds finite label window")
    elif kind == "event_exit":
        expr, dtype, lookback, xs = _expression(value["expression"], bounds, clock)
        if dtype != "bool":
            raise ValueError("event_exit requires a boolean expression")
        result["expression"] = expr
    elif kind == "stop":
        fraction = _number(value["loss_fraction"])
        if not 0 < fraction < 1:
            raise ValueError("stop loss_fraction must be between zero and one")
        result["loss_fraction"] = fraction
    return result, lookback, xs


def _merge_windows(windows):
    merged = []
    for start, end in sorted(windows):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def _symbol_coverage(value, data, cutoff):
    # A receipt may cover one contract against one frozen input. It does not
    # certify the market catalogue or a cross-sectional decision.
    receipts = value.get("symbol_coverage", [])
    if type(receipts) is not list:
        raise ValueError("symbol_coverage must be a list of historical receipt bindings")
    matched = {}
    for row in receipts:
        if (type(row) is not dict
                or set(row) != {"symbol", "start", "end", "known_at", "data_sha256", "receipt_sha256"}
                or not isinstance(row["symbol"], str)
                or re.fullmatch(r"[A-Z0-9]{1,30}USDT", row["symbol"]) is None):
            raise ValueError("symbol coverage receipt shape")
        start, end, known = (_time(row[key]) for key in ("start", "end", "known_at"))
        data_sha, receipt_sha = (_sha(row[key]) for key in ("data_sha256", "receipt_sha256"))
        if known > start or start >= end:
            raise ValueError("symbol coverage requires historical knowledge and an ordered interval")
        if (data_sha != data["sha256"] or start < _time(data["available_start"])
                or end > min(cutoff, _time(data["available_end"]))):
            continue
        record = {"start": _iso(start), "end": _iso(end), "known_at": _iso(known),
                  "receipt_sha256": receipt_sha}
        matched.setdefault(row["symbol"], {})[_json(record)] = record
    return {symbol: [values[key] for key in sorted(values)] for symbol, values in sorted(matched.items())}


def _covering_symbol_receipts(coverage, symbol, dependency_windows):
    receipts = coverage.get("symbol_coverage", {}).get(symbol, [])
    intervals = _merge_windows([(_time(row["start"]), _time(row["end"])) for row in receipts])
    if all(any(a <= start and end <= b for a, b in intervals) for start, end in dependency_windows):
        return sorted({row["receipt_sha256"] for row in receipts})
    return []


def _universe(value, rule, windows, cutoff):
    if value.get("schema") != "pit_universe/v1" or value.get("source_kind") != "historical_events":
        raise ValueError("historical PIT events required; current exchangeInfo is not historical eligibility")
    if value.get("coverage") not in {"complete", "incomplete"}:
        raise ValueError("universe must declare complete/incomplete historical coverage")
    events, future = {}, 0
    for event in value["events"]:
        if not isinstance(event.get("eligible"), bool) or not isinstance(event.get("symbol"), str) or not event["symbol"]:
            raise ValueError("eligibility events require a symbol and boolean eligible")
        known, effective = _time(event["known_at"]), _time(event["effective_at"])
        if known > cutoff:
            future += 1
            continue
        if any(event.get(k) != rule[k] for k in ("exchange", "market", "quote")):
            continue
        normalized = {"symbol": event["symbol"], "known_at": _iso(known),
                      "effective_at": _iso(effective), "eligible": event["eligible"]}
        events.setdefault(event["symbol"], {})[_json(normalized)] = normalized
    facts, intervals = [], []
    for symbol, unique in sorted(events.items()):
        rows = sorted(unique.values(), key=lambda e: (max(_time(e["known_at"]), _time(e["effective_at"])), _json(e)))
        transitions = {}
        for row in rows:
            at = max(_time(row["known_at"]), _time(row["effective_at"]))
            if at in transitions and transitions[at] != row["eligible"]:
                raise ValueError("conflicting eligibility at the same availability time: " + symbol)
            transitions[at] = row["eligible"]
            facts.append(row)
        ordered, previous = [], False
        for at, eligible in sorted(transitions.items()):
            if eligible != previous:
                ordered.append((at, eligible))
                previous = eligible
        for start, end in windows:
            state, cursor = False, start
            for at, eligible in ordered:
                if at <= start:
                    state = eligible
                    continue
                if at >= end:
                    break
                if state and cursor < at:
                    intervals.append({"symbol": symbol, "start": _iso(cursor), "end": _iso(at)})
                cursor, state = at, eligible
            if state and cursor < end:
                intervals.append({"symbol": symbol, "start": _iso(cursor), "end": _iso(end)})
    # Window boundaries and redundant eligibility announcements are provenance,
    # not distinct membership states. Canonical union prevents duplicate trials.
    by_symbol = {}
    for row in intervals:
        by_symbol.setdefault(row["symbol"], []).append((_time(row["start"]), _time(row["end"])))
    intervals = [{"symbol": symbol, "start": _iso(a), "end": _iso(b)}
                 for symbol, spans in sorted(by_symbol.items()) for a, b in _merge_windows(spans)]
    return intervals, {"status": "DECLARED_COMPLETE" if value["coverage"] == "complete" else "UNKNOWN",
                       "source_kind": "historical_events", "future_known_events_ignored": future,
                       "content_sha256": _hash({"membership_intervals": intervals, "coverage": value["coverage"]}),
                       "source_facts_sha256": _hash(sorted(facts, key=_json)),
                       "declared_snapshot_sha256": value.get("snapshot_sha256")}


def _native_history(record, target_ids, chains):
    """Read F.append_trial originals; check only this page's lifecycle links.

    The producer's record digest deliberately differs from _hash: its JSON has
    default separators and ensure_ascii=True (producer.freqai_research.digest).
    Input files, runtime admission and result artifacts are not read here.
    """
    classification, body = record.get("classification"), record.get("result")
    correction = classification == "FREQAI_EXPERIMENT_CORRECTION"
    fields = {"classification", "experiment_id", "result", "record_id"}
    if correction:
        fields.add("correction_of")
    if (classification not in {"FREQAI_EXPERIMENT", "FREQAI_EXPERIMENT_CORRECTION"}
            or set(record) != fields or not isinstance(body, dict)
            or body.get("kind") != "OFFLINE_EVALUATE_BATCH_V1"
            or body.get("state") not in {"READY", "RUNNING", "RESULT", "DECIDED", "FAILED"}):
        raise ValueError("generator history: invalid native trial record")
    raw = json.dumps({k: v for k, v in record.items() if k != "record_id"},
                     sort_keys=True, allow_nan=False).encode()
    if record["record_id"] != hashlib.sha256(raw).hexdigest():
        raise ValueError("generator history: native record digest changed")
    identity, state, record_id = record["experiment_id"], body["state"], record["record_id"]
    if identity not in target_ids:
        return state
    prior = chains.get(identity)
    if prior is not None and record_id in prior["seen"]:
        return state  # The same original in repeated exports is not a new trial.
    if prior is None:
        if correction or state != "READY" or set(body) != {"kind", "state", "spec"} or not isinstance(body["spec"], dict):
            raise ValueError("generator history: native READY origin missing")
        chains[identity] = {"registration": record_id, "latest": record_id,
                            "state": state, "recipe_key": None, "result": None,
                            "seen": {record_id}}
        return state
    transitions = {"READY": {"RUNNING"}, "RUNNING": {"RESULT", "FAILED"}, "RESULT": {"DECIDED"}}
    recipe = body.get("recipe_key")
    if (not correction or record["correction_of"] != prior["latest"]
            or state not in transitions.get(prior["state"], set())
            or body.get("registration_record_id") != prior["registration"]
            or not isinstance(recipe, str) or not re.fullmatch(r"[0-9a-f]{64}", recipe)
            or prior["recipe_key"] is not None and recipe != prior["recipe_key"]
            or state == "DECIDED" and body.get("result_record_id") != prior["result"]):
        raise ValueError("generator history: native lifecycle link changed")
    prior.update(latest=record_id, state=state, recipe_key=recipe)
    prior["seen"].add(record_id)
    if state == "RESULT":
        prior["result"] = record_id
    return state


def _trial_id(candidate_id, frozen_context, *, legacy_selection=None):
    context = {k:v for k,v in frozen_context.items() if k != "selection"}
    if legacy_selection is not None:
        context["selection"] = {**frozen_context["selection"], **legacy_selection}
    return "rg1_" + _hash({"candidate_id": candidate_id, "frozen_context": context})


def _historical_selections(spec, current):
    supplied = spec.get("historical_selections", [])
    fields = ("minimum_trades", "maximum_survivors")
    if not isinstance(supplied, list) or any(
            not isinstance(row, dict) or set(row) != set(fields) for row in supplied):
        raise ValueError("historical selections must be pairs from frozen campaigns")
    values = {tuple(_positive_int(row[k], k) for k in fields) for row in supplied}
    values.add(tuple(current[k] for k in fields))
    return [dict(zip(fields, values)) for values in sorted(values)]


def _legacy_flat_trial(record, identity):
    """Use a retained proposal only when its full old identity recomputes."""
    candidate = record.get("candidate_id")
    context = record.get("frozen_context")
    if (not isinstance(candidate, str) or not re.fullmatch(r"cg1_[0-9a-f]{64}", candidate)
            or not isinstance(context, dict) or not isinstance(context.get("selection"), dict)):
        return None
    try:
        selection = context["selection"]
        for field in ("minimum_trades", "maximum_survivors"):
            _positive_int(selection[field], field)
        if _trial_id(candidate, context, legacy_selection=selection) == identity:
            return _trial_id(candidate, context)
    except (KeyError, TypeError, ValueError):
        return None
    return None


def _history(records, target_ids):
    known, unmapped, total, statuses, chains = set(), 0, 0, {}, {}
    isolated = {"records": 0, "examples": [], "scope": "NON_TARGET_GENERATED_TRIALS_ONLY"}
    flat_with_native_fields = unmatched_digest_only = 0
    for record in records:
        total += 1
        if not isinstance(record, dict):
            unmapped += 1
            statuses["MALFORMED"] = statuses.get("MALFORMED", 0) + 1
            continue
        flat_identity = record.get("generator_trial_id", record.get("trial_id"))
        explicit_flat = isinstance(flat_identity, str) and re.fullmatch(r"rg1_[0-9a-f]{64}", flat_identity)
        native = (str(record.get("classification", "")).startswith("FREQAI_EXPERIMENT")
                  or not explicit_flat and ({"experiment_id", "result", "record_id"} <= set(record)
                                           or "experiment_id" in record and "correction_of" in record))
        if explicit_flat and not native and {"classification", "experiment_id", "result", "record_id", "correction_of"} & set(record):
            flat_with_native_fields += 1
        identity = (record.get("experiment_id") if native else
                    flat_identity)
        mapped = isinstance(identity, str) and re.fullmatch(r"rg1_[0-9a-f]{64}", identity)
        body = record.get("result")
        status = str(body.get("state", "UNKNOWN") if native and isinstance(body, dict)
                     else record.get("status", "UNKNOWN"))
        if native and mapped:
            try:
                status = _native_history(record, target_ids, chains)
            except (ValueError, TypeError, KeyError, AttributeError) as error:
                if identity in target_ids:
                    raise
                # Match F._offline_records' isolation of unrelated bad originals.
                # Keep the row and its declared state in the coverage denominator;
                # it is not a verified mapping and cannot suppress a page target.
                isolated["records"] += 1
                if len(isolated["examples"]) < 3:
                    isolated["examples"].append({"record_number": total, "experiment_id": identity,
                        "record_id": record.get("record_id"), "declared_state": status,
                        "reason": str(error)[:256]})
                statuses[status] = statuses.get(status, 0) + 1
                continue
        statuses[status] = statuses.get(status, 0) + 1
        if mapped:
            evaluation = target_ids.get(identity)
            if evaluation is None:
                reconstructed = None if native else _legacy_flat_trial(record, identity)
                if reconstructed is None:
                    # An unmatched digest may be for another page or an
                    # original allocation whose cap was not supplied.
                    unmatched_digest_only += 1
                else:
                    evaluation = target_ids.get(reconstructed)
            if evaluation is not None:
                known.add(evaluation)
        else:
            unmapped += 1
    latest_states = {}
    for chain in chains.values():
        state = chain["state"]
        latest_states[state] = latest_states.get(state, 0) + 1
    status = "UNKNOWN" if unmapped or isolated["records"] or unmatched_digest_only else "MAPPED"
    return known, {"status": status, "records": total,
                   "unmatched_digest_only_records": unmatched_digest_only,
                   "mapped_records": total - unmapped - isolated["records"], "unmapped_records": unmapped,
                   "matched_unique_trials": len(known), "status_counts": statuses,
                   "isolated_native": isolated, "flat_rows_with_native_fields": flat_with_native_fields,
                   "scope": "provided_original_ledger_export_only",
                   "native_current_page": {"registered_unique": len(chains),
                       "normalized_evaluation_count": len({target_ids[identity] for identity in chains}),
                       "latest_state_counts": latest_states,
                       "integrity": "RECORD_DIGEST_AND_LIFECYCLE_LINKS_ONLY",
                       "admission_and_result_artifacts": "NOT_VERIFIED",
                       "durable_conclusions": "UNKNOWN"}}


def _has_xs(value):
    if isinstance(value, dict):
        return value.get("op") in {"xs_zscore", "rank_at_same_time", "rank"} or any(_has_xs(v) for v in value.values())
    return isinstance(value, list) and any(_has_xs(v) for v in value)


def _unique(values):
    return [v for _, v in sorted({_json(v): v for v in values}.items())]


def _prepare(spec, universe):
    if spec.get("schema") != "research_generator/v1" or spec.get("grammar_version") != "typed_expression/v1":
        raise ValueError("unsupported campaign or grammar schema")
    cutoff = _time(spec["source_cutoff"])
    bounds = {"max_ast_nodes": _positive_int(spec["bounds"]["max_ast_nodes"], "max_ast_nodes"),
              "max_ast_depth": _positive_int(spec["bounds"]["max_ast_depth"], "max_ast_depth"),
              "max_lookback_seconds": _seconds(spec["bounds"]["max_lookback"])}
    budget = {k: _positive_int(spec["compute_budget"][k], k)
              for k in ("max_scanned_candidates", "max_emitted_candidates")}
    rule = spec["universe_rule"]
    if rule != {"exchange": "binance_usdm", "market": "perpetual", "quote": "USDT", "include_delisted": True}:
        raise ValueError("v1 supports all historical Binance USD-M USDT perpetuals, including delisted")
    split = spec["split"]
    windows = sorted((_time(w["start"]), _time(w["end"])) for w in split["windows"])
    if not windows or any(a >= b for a, b in windows) or any(windows[i][1] > windows[i+1][0] for i in range(len(windows)-1)):
        raise ValueError("split windows must be nonempty, ordered and disjoint")
    role_by_window = {}
    for window in split["windows"]:
        role = window.get("role", "development")
        if role not in {"development", "validation"}:
            raise ValueError("generation windows must not access the sealed final holdout")
        role_by_window[(_time(window["start"]), _time(window["end"]))] = role
    frozen_split = {"windows": [{"start": _iso(a), "end": _iso(b), "role": role_by_window[(a,b)]} for a, b in windows],
                    "purge_seconds": _seconds(split["purge"]), "embargo_seconds": _seconds(split["embargo"])}
    data = spec["data_snapshot"]
    frozen_data = {"sha256": _sha(data["sha256"]), "bar_seconds": _seconds(data["bar_duration"]),
                   "available_start": _iso(_time(data["available_start"])), "available_end": _iso(_time(data["available_end"]))}
    if _time(frozen_data["available_start"]) >= _time(frozen_data["available_end"]):
        raise ValueError("data availability window is empty")
    costs = spec["costs"]
    if set(costs) != {"commission_bps", "commission_multiplier", "slippage_bps", "funding"} or costs["funding"] != "actual_signed":
        raise ValueError("costs require commission, multiplier, slippage and actual signed funding")
    costs = {k: _number(v) if k != "funding" else v for k, v in costs.items()}
    if costs["commission_bps"] < 0 or costs["slippage_bps"] < 0 or costs["commission_multiplier"] != 2:
        raise ValueError("coarse protocol requires doubled commission and actual signed funding")
    selection = spec["selection"]
    if (set(selection) != {"minimum_trades", "maximum_survivors", "metric", "positive_net_required"} or
            selection["metric"] != "development_net_after_costs" or selection["positive_net_required"] is not True):
        raise ValueError("selection must freeze development net, a positive-net screen and survivor capacity")
    selection = {**selection, **{k: _positive_int(selection[k], k) for k in ("minimum_trades", "maximum_survivors")}}
    intervals, coverage = _universe(universe, rule, windows, cutoff)
    symbol_coverage = _symbol_coverage(universe, frozen_data, cutoff)
    if symbol_coverage:
        coverage["symbol_coverage"] = symbol_coverage
    symbols = sorted({row["symbol"] for row in intervals})
    evaluator = {"sha256": _sha(spec["evaluator"]["sha256"]), "config": spec["evaluator"].get("config", {})}
    frozen = {"data_snapshot": frozen_data, "evaluator": evaluator, "costs": costs,
              "split": frozen_split, "selection": selection,
              "source_cutoff": _iso(cutoff), "universe_content_sha256": coverage["content_sha256"]}
    clocks = sorted({_seconds(v) for v in spec["observation_clocks"]})
    holdings = _unique(spec["holding_rules"])
    if not clocks or not holdings:
        raise ValueError("at least one observation clock and holding rule required")
    families = []
    for family in spec["families"]:
        if family["baseline"] not in {"flat", "reverse", "buy_hold"}:
            raise ValueError("unsupported baseline")
        grid = {k: _unique(v) for k, v in sorted(family.get("parameter_grid", {}).items())}
        if any(not v for v in grid.values()):
            raise ValueError("parameter grids must be finite, nonempty lists")
        referenced = _refs(family["expression"]) | _refs(holdings)
        if set(grid) != referenced:
            raise ValueError("parameter grid must exactly match consumed parameters")
        family_symbols = [None] if _has_xs(family["expression"]) or _has_xs(holdings) else symbols
        dimensions = [clocks, holdings] + list(grid.values()) + [family_symbols]
        semantic_template = {"expression": family["expression"], "grid": grid, "baseline": family["baseline"]}
        families.append({"family": family, "grid": grid, "dimensions": dimensions,
                         "size": math.prod(len(v) for v in dimensions), "template": semantic_template})
    grouped = {}
    for entry in families:
        grouped.setdefault(_json(entry["template"]), []).append(entry)
    families = []
    for entries in grouped.values():
        entry = dict(entries[0])
        origins = _unique([{"family_id": item["family"].get("family_id"),
                            "source_ref": item["family"].get("source_ref")} for item in entries])
        if len(origins) > 1:
            # Sources describe one scientific template; they neither create
            # extra trials nor depend on the order in which cards arrived.
            entry["family"] = {**entry["family"], **origins[0]}
            entry["family_provenance"] = origins
        families.append(entry)
    families.sort(key=lambda f: _json(f["template"]))
    if not families:
        raise ValueError("at least one family required")
    identity = {"grammar": spec["grammar_version"], "templates": _unique([f["template"] for f in families]),
                "clocks": clocks, "holdings": holdings, "frozen": frozen, "rule": rule,
                "universe_source_facts_sha256": coverage["source_facts_sha256"],
                "bounds": bounds, "budget": budget, "delay": _seconds(spec["decision_delay"])}
    if symbol_coverage:
        identity["symbol_coverage"] = symbol_coverage
    historical_selections = _historical_selections(spec, selection)
    if len(historical_selections) > 1:
        identity["historical_selections"] = historical_selections
    return families, bounds, budget, rule, frozen, intervals, coverage, _hash(identity), historical_selections


def _at(index, families):
    """Round-robin family coordinates without materializing their products."""
    lo, hi = 0, max(f["size"] for f in families)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if sum(min(mid, f["size"]) for f in families) <= index:
            lo = mid
        else:
            hi = mid - 1
    offset = index - sum(min(lo, f["size"]) for f in families)
    entry = [f for f in families if f["size"] > lo][offset]
    coordinate, local = [], lo
    for values in reversed(entry["dimensions"]):
        local, remainder = divmod(local, len(values))
        coordinate.append(values[remainder])
    return entry, list(reversed(coordinate))


def _candidate(spec, entry, coordinate, bounds, rule, frozen, intervals, coverage, history_coverage, universe,
               *, dependency_cache=None):
    family = entry["family"]
    clock, holding, *values = coordinate
    symbol = values.pop()
    parameters = dict(zip(entry["grid"], values))
    if _refs(family["expression"]) | _refs(holding) != set(parameters):
        raise ValueError("unused parameter in this holding-rule coordinate")
    expression, dtype, lookback, xs = _expression(_resolve(family["expression"], parameters), bounds, clock)
    if dtype != "bool":
        raise ValueError("candidate entry expression must be boolean")
    hold, exit_lookback, exit_xs = _holding(_resolve(holding, parameters), bounds, clock)
    xs, lookback = xs or exit_xs, max(lookback, exit_lookback)
    if xs != (symbol is None):
        raise ValueError("cross-sectional scope differs across holding rules; split the family")
    label = hold["label_window_seconds"]
    delay = _seconds(spec["decision_delay"])
    if min(frozen["split"]["purge_seconds"], frozen["split"]["embargo_seconds"]) < label + delay:
        raise ValueError("purge and embargo must cover the finite label window and decision delay")
    membership = [dict(row) for row in intervals if xs or row["symbol"] == symbol]
    dependency_windows = _merge_windows([
        (_time(window["start"]) - timedelta(seconds=lookback),
         _time(window["end"]) + timedelta(seconds=label + delay))
        for window in frozen["split"]["windows"]])
    key = tuple(dependency_windows)
    # One page has one frozen catalogue, rule and cutoff. Keep only the most
    # recent dependency window, so a wide grid cannot retain one universe per
    # coordinate. The cache never survives generate_page or escapes it.
    if dependency_cache is None or key not in dependency_cache:
        dependency_membership, _ = _universe(universe, rule, dependency_windows, _time(frozen["source_cutoff"]))
        if dependency_cache is not None:
            dependency_cache.clear()
            dependency_cache[key] = dependency_membership
    else:
        dependency_membership = dependency_cache[key]
    # Returned proposals may be edited by their caller; never alias cached rows.
    dependency_membership = [dict(row) for row in dependency_membership if xs or row["symbol"] == symbol]
    strategy = {"grammar_version": spec["grammar_version"], "expression": expression,
                "observation_clock_seconds": clock, "holding_rule": hold, "baseline": family["baseline"],
                "universe_rule": dict(rule), "symbol": symbol,
                "decision_delay_seconds": delay,
                "data_visibility_policy": "closed_and_available_at_decision_no_future_revisions"}
    candidate_id = "cg1_" + _hash(strategy)
    # Catalog provenance outside this candidate's evaluated scope must not turn
    # failed trials into new ones. The cutoff constrains available membership;
    # changing its label alone cannot create a new trial of identical inputs.
    identity_context = {k: v for k, v in frozen.items() if k != "source_cutoff"}
    identity_context["universe_content_sha256"] = _hash({"membership_intervals": dependency_membership,
                                                         "coverage": coverage["status"]})
    trial_id = _trial_id(candidate_id, identity_context)
    pending = []
    scoped_receipts = []
    if coverage["status"] != "DECLARED_COMPLETE":
        if not xs:
            scoped_receipts = _covering_symbol_receipts(coverage, symbol, dependency_windows)
        if not scoped_receipts:
            pending.append("INCOMPLETE_HISTORICAL_UNIVERSE")
    if not membership:
        pending.append("NO_POINT_IN_TIME_MEMBERS")
    data = frozen["data_snapshot"]
    if clock < data["bar_seconds"] or clock % data["bar_seconds"]:
        pending.append("OBSERVATION_CLOCK_REQUIRES_FINER_DATA")
    if hold.get("duration_seconds", data["bar_seconds"]) % data["bar_seconds"]:
        pending.append("HOLDING_RULE_REQUIRES_FINER_DATA")
    for window in frozen["split"]["windows"]:
        if (_time(window["start"]) - _time(data["available_start"])).total_seconds() < lookback:
            pending.append("INSUFFICIENT_PAST_DATA")
        latest = min(_time(data["available_end"]), _time(frozen["source_cutoff"]))
        if (latest - _time(window["end"])).total_seconds() < label + strategy["decision_delay_seconds"]:
            pending.append("FINITE_LABEL_END_NOT_COVERED")
    return {**strategy, "candidate_id": candidate_id, "trial_id": trial_id,
            "campaign_id": spec.get("campaign_id"), "revision": spec.get("revision"),
            "family_id": family.get("family_id"), "source_ref": family.get("source_ref"),
            **({"family_provenance": [dict(origin) for origin in entry["family_provenance"]]}
               if "family_provenance" in entry else {}),
            "parameters": parameters, "membership_intervals": membership, "cross_sectional": xs,
            "dependency_membership_intervals": dependency_membership,
            "status": "DATA_PENDING" if pending else "PROPOSED",
            "dedup_status": "UNVERIFIED_LEGACY" if history_coverage["status"] == "UNKNOWN" else "VERIFIED_PROVIDED_HISTORY",
            "data_pending_reasons": sorted(set(pending)), "frozen_context": identity_context,
            "provenance": {"source_cutoff": frozen["source_cutoff"],
                           "universe_source_facts_sha256": coverage["source_facts_sha256"],
                           "declared_universe_snapshot_sha256": coverage["declared_snapshot_sha256"],
                           **({"single_symbol_coverage_receipts": scoped_receipts} if scoped_receipts else {})},
            "registration_status": "NOT_REGISTERED", "stage": "PROPOSED"}


def generate_page(spec, universe, history_iterable, *, cursor=None, limit=100, scan_limit=None):
    """Return one deterministic page, with a frozen finite-budget continuation.

Failed/retired original trials suppress duplicates exactly like successes.
Unmappable legacy records preserve UNKNOWN coverage. A bound historical
single-symbol receipt can resolve only its own proposal's coverage and does
not create a fresh trial identity. Changes in source labels
and campaign names are provenance only. Actual data/cost/evaluator changes may
create new trials of the same candidate; they never create a new mechanism.
Selection applies to existing evaluations. Preserve pre-change records
by matching original proposals or, for old digest-only exports, by supplying
historical_selections from those frozen campaigns. An unmatched digest can be
outside the page or need an original selection. Report UNKNOWN coverage when
neither can be confirmed.
"""
    _positive_int(limit, "limit")
    scan_limit = max(limit, limit * 10) if scan_limit is None else _positive_int(scan_limit, "scan_limit")
    (families, bounds, budget, rule, frozen, intervals, coverage, fingerprint,
     historical_selections) = _prepare(spec, universe)
    size = sum(f["size"] for f in families)
    index, scanned_total, emitted_total, seen = 0, 0, 0, set()
    if cursor is not None:
        if cursor.get("schema") != "research_generator_cursor/v1" or cursor.get("fingerprint") != fingerprint:
            raise ValueError("cursor does not match the frozen campaign inputs")
        index, scanned_total, emitted_total = (cursor[k] for k in ("next_index", "scanned_total", "emitted_total"))
        if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in (index, scanned_total, emitted_total)):
            raise ValueError("invalid cursor counters")
        seen = set(cursor["seen_trial_ids"])
        if (index != scanned_total or index > size or scanned_total > budget["max_scanned_candidates"] or
                emitted_total > budget["max_emitted_candidates"] or len(seen) != emitted_total or
                any(not isinstance(v, str) or not re.fullmatch(r"rg1_[0-9a-f]{64}", v) for v in seen)):
            raise ValueError("cursor exceeds its frozen batch or has inconsistent identities")
    # Only page-target hashes are retained while the full original ledger is
    # streamed. The coordinate range is regenerated after coverage is known;
    # this avoids materializing the Cartesian product or a million-record set.
    stop_index = min(size, index + scan_limit, index + budget["max_scanned_candidates"] - scanned_total)
    target_ids, dependency_cache = {}, {}
    for target_index in range(index, stop_index):
        entry, coordinate = _at(target_index, families)
        try:
            proposed = _candidate(spec, entry, coordinate, bounds, rule, frozen, intervals, coverage,
                                  {"status": "UNKNOWN"}, universe, dependency_cache=dependency_cache)
        except (ValueError, TypeError, KeyError):
            continue
        identity = proposed["trial_id"]
        target_ids[identity] = identity
        for selection in historical_selections:
            old_id = _trial_id(proposed["candidate_id"], proposed["frozen_context"], legacy_selection=selection)
            target_ids[old_id] = identity
    already_emitted = {target_ids.get(trial, trial) for trial in seen}
    historical, history_coverage = _history(history_iterable, target_ids)
    candidates, invalids = [], []
    counts = {"proposed": 0, "invalid": 0, "duplicate_reused": 0, "emitted": 0, "registered_unique": 0}
    while (index < size and counts["proposed"] < scan_limit and len(candidates) < limit and
           scanned_total < budget["max_scanned_candidates"] and emitted_total < budget["max_emitted_candidates"]):
        entry, coordinate = _at(index, families)
        raw_index = index
        index += 1
        scanned_total += 1
        counts["proposed"] += 1
        try:
            candidate = _candidate(spec, entry, coordinate, bounds, rule, frozen, intervals, coverage,
                                   history_coverage, universe, dependency_cache=dependency_cache)
        except (ValueError, TypeError, KeyError) as error:
            invalids.append({"coordinate": raw_index, "family_id": entry["family"].get("family_id"), "reason": str(error)})
            counts["invalid"] += 1
            continue
        identity = candidate["trial_id"]
        if identity in historical or identity in already_emitted:
            counts["duplicate_reused"] += 1
            continue
        seen.add(identity)
        already_emitted.add(identity)
        candidates.append(candidate)
        emitted_total += 1
        counts["emitted"] += 1
    exhausted = index >= size
    budget_exhausted = scanned_total >= budget["max_scanned_candidates"] or emitted_total >= budget["max_emitted_candidates"]
    next_cursor = None if exhausted or budget_exhausted else {
        "schema": "research_generator_cursor/v1", "fingerprint": fingerprint, "next_index": index,
        "scanned_total": scanned_total, "emitted_total": emitted_total, "seen_trial_ids": sorted(seen)}
    return {"schema": "research_candidate_page/v1", "candidates": candidates, "invalids": invalids,
            "counts": counts, "history_coverage": history_coverage, "universe_coverage": coverage,
            "space_size": size, "exhausted": exhausted, "budget_exhausted": budget_exhausted,
            "scanned_total": scanned_total, "emitted_total": emitted_total, "next_cursor": next_cursor,
            "registration_status": "NOT_REGISTERED", "evaluation_status": "NOT_EVALUATED",
            "history_denominator_policy": "retain all original statuses; proposed pages are not observed trials",
            "legacy_history_selections_checked": historical_selections}

