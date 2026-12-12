"""Render the reviewed hourly return rule for a registered execution-cost comparison.

This producer returns source bytes as text. Account policy, order identity, venue
filters, costs and reconciliation remain with the existing execution services.
"""
import ast
import hashlib
import json
import re
from datetime import timedelta
from decimal import Decimal

from producer.cost_quote_window_v2 import _pairs, canonical, cost_probe_window, registered_probe_engine, stamp
from producer.forward_paper_eligibility import verify_original_record
from producer.node_runtime_v1 import LOCAL_IMAGE, LOCAL_IMAGE_11


STRATEGY_CLASS = "QFFrozenReturnCostProbe"
# A registered trial can name its source, but cannot introduce executable code.
# This is the reviewed generated_return_forward/v2 artifact for the four-pair rule.
_REVIEWED_PAPER_SHA = "a27741311c887881fcc8135ef9a2e18927f9f74d78b016c5f85897aa330dc2e2"
ORIGINAL_PINS = {
    "strategies/strategy.py": "strategy_sha256",
    "strategies/FORWARD.json": "freeze_sha256",
    "SOURCE_PLAN.json": "source_plan_bundle_sha256",
    "CANDIDATE.json": "candidate_bundle_sha256",
    "config.json": "config_sha256",
}


def _check(condition, reason):
    if not condition:
        raise ValueError("return_cost_probe_" + reason)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def original_paper_engine(frozen):
    """Identify the capture from the immutable native paper, independently of a request."""
    if "engine_transition" not in frozen:
        return "2026.10", LOCAL_IMAGE
    transition = frozen["engine_transition"]
    _check(isinstance(transition, dict) and set(transition) == {"engine", "image", "scope", "predecessor_freeze"}
           and transition["engine"] == "2026.11" and transition["image"] == LOCAL_IMAGE_11
           and transition["scope"] == "NEW_INDEPENDENT_NATIVE_BOOK"
           and isinstance(transition["predecessor_freeze"], str)
           and re.fullmatch("[0-9a-f]{64}", transition["predecessor_freeze"]), "paper_engine_transition")
    return "2026.11", LOCAL_IMAGE_11


def registered_fee_policy(plan_raw, plan_pin, prereg_raw, file_pins, query, producer):
    """Rebuild the Hub plan identity from the frozen three execution inputs, before signing evidence."""
    _check(type(plan_raw) is bytes and 0 < len(plan_raw) <= 50000 and _sha(plan_raw) == plan_pin,
           "fee_plan_original")
    plan = json.loads(plan_raw, object_pairs_hook=_pairs)
    row = json.loads(prereg_raw)
    trial = row["result"]
    sampling = trial["execution_cost_sampling"]
    start, end = cost_probe_window(trial, sampling["authorization_source"])
    _check(isinstance(plan, dict) and {"start", "end"} <= plan.keys(), "fee_plan_window")
    requested = dict(sampling, start=plan["start"], end=plan["end"])
    plan_start, plan_end = cost_probe_window({"execution_cost_sampling": requested}, sampling["authorization_source"])
    _check(start <= plan_start < plan_end <= end, "fee_plan_window")
    _check(set(file_pins) == {"strategy.py", "params.json", "config_fragment.json"}, "fee_plan_candidate")
    expected = dict(schema="qf.live.cost-probe-plan.v1", experiment_id=row["experiment_id"],
                    origin_trial_record_id=row["record_id"], prereg_sha256=_sha(prereg_raw),
                    authorization_source=sampling["authorization_source"], candidate_sha256=_sha(canonical(file_pins)),
                    pairs=trial["pairs"], entry_sizing=sampling["entry_sizing"], purpose=sampling["purpose"],
                    start=plan["start"], end=plan["end"])
    engine = registered_probe_engine(trial)
    if engine == "2026.11":
        expected.update(schema="qf.live.cost-probe-plan.v2", engine=engine)
    _check(plan == expected, "fee_plan_binding")
    _check(set(query) == {"account_scope", "reader_source_commit"}, "fee_query")
    return dict(schema_version=2, mode="ROOT_REGISTERED_PROBE_V1", producer_id=producer,
                pairs=plan["pairs"], plan_sha256=plan_pin, plan_valid_until=plan["end"], **query)


def _parent_settings(candidate, settings):
    # The original v2 bundle retained the dependency-universe hash but omitted
    # its interval list. Only a whole dependency window can be reconstructed
    # from the frozen clock. The native reader must verify its original hash.
    if "dependency_membership_intervals" not in candidate:
        context = candidate["frozen_context"]
        _check("universe_content_sha256" in context, "parent_membership_pin")
        window, = context["split"]["windows"]
        start = stamp(window["start"]) - timedelta(hours=settings["lookback_hours"])
        end = stamp(window["end"]) + timedelta(seconds=(
            candidate["holding_rule"]["label_window_seconds"] + candidate["decision_delay_seconds"]))
        interval = dict(symbol=candidate["symbol"], start=start.isoformat().replace("+00:00", "Z"),
                        end=end.isoformat().replace("+00:00", "Z"))
        candidate = dict(candidate, dependency_membership_intervals=[interval])
    # Reading the signer profile must not import Freqtrade before its pinned signing dependency.
    from producer.historical_return_strategy import from_candidate
    return from_candidate(candidate)


def _verify_pair(pair, member, plan_text, candidate_text, settings):
    for ref, body in ((member["parent_plan"], plan_text), (member["parent_candidate"], candidate_text)):
        raw = body.encode()
        _check(len(raw) == ref["bytes"] and _sha(raw) == ref["sha256"], "parent_original")
    plan, candidate = json.loads(plan_text), json.loads(candidate_text)
    identity = plan["recipe_identity"]
    _check(plan["generated_candidate"] == member["parent_candidate"]
           and candidate["trial_id"] == member["parent_trial_id"]
           and candidate["candidate_id"] == member["candidate_id"] == identity["generator_mechanism"]
           and identity["strategy"] == "QFHistoricalReturn" and identity["timeframe"] == "1h"
           and identity["pair"] == pair and candidate["symbol"] == pair.replace("/USDT:USDT", "USDT")
           and identity["return_settings"] == settings == _parent_settings(candidate, settings), "parent_rule")


def _methods(source, name, keys):
    tree = ast.parse(source)
    cls, = (c for c in tree.body if isinstance(c, ast.ClassDef) and c.name == name)
    methods = {node.name: node for node in cls.body if isinstance(node, ast.FunctionDef)}
    return "\n\n".join(ast.get_source_segment(source, methods[key], padded=True)
                        for key in keys)


def _source(paper, settings, binding):
    historical = _methods(paper, "QFHistoricalReturn", (
        "populate_indicators", "populate_entry_trend", "populate_exit_trend", "custom_exit"))
    forward = _methods(paper, "QFFrozenReturnPaper", (
        "populate_entry_trend", "confirm_trade_entry", "check_entry_timeout"))
    # The callback implementations are taken verbatim from the reviewed bytes;
    # the paper-only initializer, paper book and locks are not part of the export.
    return f'''from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from freqtrade.strategy import IStrategy

FROZEN_RULE_BINDING = {binding!r}


class _DelayedReturn(IStrategy):
{historical}


class _ForwardClock(_DelayedReturn):
{forward}


class {STRATEGY_CLASS}(_ForwardClock):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    startup_candle_count = {settings["lookback_hours"] + 2}
    process_only_new_candles = True
    position_adjustment_enable = False
    can_short = False
    minimal_roi = {{}}
    # Historical engine stop. The execution service owns sizing.
    stoploss = -0.99
    signal_kind = "past_return"
    lookback_hours = {settings["lookback_hours"]}
    hold_hours = {settings["hold_hours"]}
    threshold = {settings["threshold"]!r}
    _pairs = frozenset(FROZEN_RULE_BINDING["parents"])
    _start = datetime.fromisoformat(FROZEN_RULE_BINDING["start"].replace("Z", "+00:00"))
    end = datetime.fromisoformat(FROZEN_RULE_BINDING["paper_end"].replace("Z", "+00:00"))
    _sample_end = datetime.fromisoformat(FROZEN_RULE_BINDING["sample_end"].replace("Z", "+00:00"))

    def populate_entry_trend(self, dataframe, metadata):
        frame = super().populate_entry_trend(dataframe, metadata)
        available = frame["date"] + pd.Timedelta(hours=1)
        frame.loc[available >= self._sample_end, "enter_long"] = 0
        return frame

    def confirm_trade_entry(self, pair, order_type, amount, rate, time_in_force,
                            current_time, entry_tag, side, **kwargs):
        return (current_time.tzinfo is not None and current_time < self._sample_end
                and super().confirm_trade_entry(pair, order_type, amount, rate, time_in_force,
                                                current_time, entry_tag, side, **kwargs))

    def check_entry_timeout(self, pair, trade, order, current_time, **kwargs):
        return current_time >= self._sample_end or super().check_entry_timeout(
            pair, trade, order, current_time, **kwargs)
'''


def render(prereg_raw, paper_originals, *, expected_prereg_sha256, authorization_source):
    """Verify original byte pins and return a self-contained Freqtrade strategy."""
    _check(_sha(prereg_raw) == expected_prereg_sha256, "prereg_pin")
    row = json.loads(prereg_raw)
    origin, experiment, trial = row["record_id"], row["experiment_id"], row["result"]
    verify_original_record(row, {origin: "FREQAI_DEFAULT_JSON_V1"})
    start, end = cost_probe_window(trial, authorization_source)
    scope = trial["execution_cost_sampling"]
    _check(row["classification"] == "FREQAI_EXPERIMENT" and trial["experiment_id"] == experiment
           and trial["classification"] == "FORWARD_PREREGISTRATION"
           and trial["family"] == "GENERATED_PAST_RETURN_1H"
           and trial["purpose"] == scope["purpose"] and trial["economic_qualification"] == "NOT_GRANTED"
           and stamp(trial["at"]) < start, "registration")
    parent = trial["parent_paper"]
    _check(set(paper_originals) == set(ORIGINAL_PINS)
           and all(_sha(paper_originals[name]) == parent[key] for name, key in ORIGINAL_PINS.items()),
           "paper_original")
    _check(parent["strategy_sha256"] == _REVIEWED_PAPER_SHA, "unsupported_paper_source")
    frozen, config, plans, candidates = (json.loads(paper_originals[name]) for name in
            ("strategies/FORWARD.json", "config.json", "SOURCE_PLAN.json", "CANDIDATE.json"))
    pairs, members = trial["pairs"], parent["parent_plans"]
    execution, settings, rule = frozen["execution"], frozen["settings"], trial["rule"]
    engine, _ = original_paper_engine(frozen)
    _check(registered_probe_engine(trial) == engine, "paper_engine_binding")
    if engine == "2026.11":
        _check(stamp(frozen["frozen_at"]) <= stamp(trial["at"]) < start
               and frozen.get("counts_as_new_hypothesis") is False
               and config.get("dry_run") is True and config.get("force_entry_enable") is False
               and not config.get("telegram") and not config.get("api_server")
               and set(config["exchange"]) == {"name", "pair_whitelist", "pair_blacklist",
                                                "skip_pair_validation", "enable_ws"}
               and frozen["engine_transition"]["predecessor_freeze"] != parent["freeze_sha256"],
               "paper_preregistration")
    _check(parent["schema"] == frozen["schema"] == "generated_return_forward/v2"
           and frozen["economic_qualification"] == "NOT_GRANTED"
           and frozen["strategy_sha256"] == parent["strategy_sha256"]
           and config["qf_return_paper"]["freeze_sha256"] == parent["freeze_sha256"]
           and config["strategy"] == "QFFrozenReturnPaper" and execution["dry_run"] is True
           and all(config.get(k) == v for k, v in execution.items())
           and execution["timeframe"] == "1h" and execution["stoploss"] == -.99
           and pairs == sorted(members) == sorted(plans) == sorted(candidates)
           and pairs == execution["exchange"]["pair_whitelist"] and len(pairs) == 4
           and frozen["parent_plans"] == members, "paper_binding")
    _check(stamp(frozen["frozen_at"]) <= stamp(frozen["forward_start"]) <= start < end
           <= stamp(frozen["observation_end"]), "paper_window")
    _check(set(settings) == {"lookback_hours", "hold_hours", "threshold"}
           and rule["timeframe"] == "1h" and rule["direction"] == "long"
           and rule["decision_delay_hours"] == 1
           and rule["lookback_hours"] == settings["lookback_hours"]
           and rule["hold_hours"] == settings["hold_hours"]
           and Decimal(rule["threshold_strict_gt"]) == Decimal(str(settings["threshold"]))
           and execution["startup_candle_count"] == settings["lookback_hours"] + 2, "rule")
    for pair in pairs:
        _verify_pair(pair, members[pair], plans[pair], candidates[pair], settings)
    binding = dict(experiment_id=experiment, origin_trial_record_id=origin,
                   prereg_sha256=expected_prereg_sha256, paper_freeze_sha256=parent["freeze_sha256"],
                   paper_strategy_sha256=parent["strategy_sha256"],
                   start=scope["start"], sample_end=scope["end"], paper_end=frozen["observation_end"],
                   parents={p: dict(trial=members[p]["parent_trial_id"],
                                    candidate=members[p]["candidate_id"],
                                    plan_sha256=members[p]["parent_plan"]["sha256"],
                                    candidate_sha256=members[p]["parent_candidate"]["sha256"])
                            for p in pairs})
    return _source(paper_originals["strategies/strategy.py"].decode(), settings, binding)
