"""Optional frozen-plan adapter; no execution, scheduler, signer or uploader.

The original writer freezes one DEV_ONLY arm and preserves the original95.
Runtime execution/adoption is a separate reviewed interface, absent here.
"""
from copy import deepcopy
import ast
import json
import os
from pathlib import Path
import re
import continuing_plan as C
import supply_core as S
H = C.H



def require_mode(root):
    if (os.environ.get("QF_LOCAL_RESEARCH_ONLY") != "1"
            or os.environ.get("QF_RESEARCH_CONCURRENCY", "1") != "1"):
        raise ValueError("local_single_unsigned_mode_required")
    manifest = S.load(C._safe(root,"NODE_SOURCE_MANIFEST.json"),{})
    if (not isinstance(manifest,dict) or not re.fullmatch(r"[0-9a-f]{40}",str(manifest.get("source_commit","")))
            or type(manifest.get("files")) is not dict):
        raise ValueError("local_adapter_missing_from_fixed_manifest")
    for name in ("producer/runtime_context_v1.py","producer/__init__.py"):
        row = manifest["files"].get(name,{})
        path = C._safe(root,name)
        if not path.is_file() or row.get("bytes") != path.stat().st_size or row.get("sha256") != S.file_hash(path):
            raise ValueError("local_adapter_missing_or_changed_in_fixed_manifest")


def public_input_pin(root):
    expected = os.environ.get("QF_PUBLIC_METADATA_SHA256")
    if expected is None:
        return None
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("public_metadata_pin_shape")
    frozen = S.load(C._safe(root,"freeze/public_egress.json"), {})
    data = os.environ.get("QF_THIN_DATA_DIR")
    if not data or not Path(data).is_absolute() or frozen.get("metadata_sha256") != expected:
        raise ValueError("public_metadata_frozen_binding")
    path = Path(data)/"public_metadata/exchangeInfo.json"
    if (path.is_symlink() or not path.is_file() or path.stat().st_size > 8_000_000
            or S.file_hash(path) != expected):
        raise ValueError("public_metadata_original_changed")
    return expected



# An explicit, single-arm development entry as the existing plan contract adapter.
# These constants are not selected by observations, the clock, or an iteration.
LOCAL_RULE = {"mechanism": "CLOSE_RETURN_24H_LONG_1X", "lookback_hours": 24,
    "maximum_hold_hours": 24, "stoploss": -0.03, "minimal_roi": {},
    "timeframe": "1h", "pair": "BTC/USDT:USDT", "stages": ["main", "cost2x", "wf1", "wf2"],
    "purpose": "DEV_ONLY", "historical_dedup": "UNKNOWN", "first_discovery_countable": False,
    "holdout": "NOT_DECLARED", "formal_qualification": "NOT_EVALUATED", "funding_evidence":"UNKNOWN"}
LOCAL_SOURCE = '''from freqtrade.strategy import IStrategy


class {name}(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = False
    startup_candle_count = 24
    process_only_new_candles = True
    minimal_roi = {{}}
    stoploss = -0.03
    position_adjustment_enable = False

    def leverage(self, pair, current_time, current_rate, proposed_leverage, max_leverage, entry_tag, side, **kwargs):
        return 1.0

    def populate_indicators(self, dataframe, metadata):
        dataframe["return_24h"] = dataframe["close"] / dataframe["close"].shift(24) - 1
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        dataframe.loc[(dataframe["return_24h"] > 0) & (dataframe["volume"] > 0), "enter_long"] = 1
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe.loc[dataframe["return_24h"] <= 0, "exit_long"] = 1
        return dataframe

    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
        return (current_time - trade.open_date_utc).total_seconds() >= 86400 and "maximum_24h"
'''


def local_context(root, input_version):
    """Only consume the already frozen input; never download or select holdout."""
    import input_versions as I
    require_mode(root)
    if (os.environ.get("QF_LOCAL_RESEARCH_ONLY") != "1"
            or os.environ.get("QF_RESEARCH_CONCURRENCY", "1") != "1"
            or type(input_version) is not str or not H.HEX.fullmatch(input_version)):
        raise ValueError("local_single_input_required")
    context = I.resolve(root, {"input_version": input_version})
    cfg, rules = context["config"], context["rules"]
    identity = context["manifest"]["identity"]
    interval = identity.get("timerange", "")
    parts = interval.split("-")
    if len(parts) != 2:
        raise ValueError("local_closed_window_required")
    start, end = map(I.day, parts)
    # I.resolve checks immutable bytes; additionally enforce the declared full
    # warmup and closed candle coverage before any local trial is registered.
    from datetime import datetime, timezone, timedelta
    if (start-timedelta(days=2) < I.day(H.OLD_OOS.split("-")[1]) or start >= end
            or end > datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
            or end-start > timedelta(days=29)
            or rules["ranges"]["in_sample"] != interval
            or rules["ranges"]["out_of_sample_reserved"] != H.OLD_OOS
            or cfg.get("timeframe") != "1h" or cfg.get("dry_run") is not True
            or cfg.get("trading_mode") != "futures" or cfg.get("margin_mode") != "isolated"
            or cfg.get("max_open_trades") != 1
            or cfg.get("exchange", {}).get("pair_whitelist") != [LOCAL_RULE["pair"]]
            or identity.get("scope") not in {"R53-native-closed-input-v1", "R40-new-closed-input-v1"}
            or rules.get("engine",{}).get("version_expected") != "2026.9"
            or set(context["data_sha256"]) != set(S.DATA_NAMES)):
        raise ValueError("local_frozen_input_scope")
    for name in S.DATA_NAMES:
        I.validate_data(Path(cfg["datadir"])/"futures"/name, name, {"identity":{"timerange":interval}})
    def no_credentials(value):
        if type(value) is dict:
            for key, item in value.items():
                if key.lower() in {"key", "secret", "password", "token", "apikey", "api_key", "api_secret"} and item:
                    raise ValueError("local_credentials_forbidden")
                no_credentials(item)
        elif type(value) is list:
            for item in value:
                no_credentials(item)
    no_credentials(cfg)
    metadata = public_input_pin(root)
    if metadata:
        context["public_market_metadata_sha256"] = metadata
    return context


def _local_identity(context):
    # Engineering commits, comments, time, iteration counters and nonces are
    # deliberately absent. Re-entry cannot make the same economic trial new.
    semantic = H.mechanism_semantic_hash(LOCAL_SOURCE.format(name="FrozenLocalIdentity"))
    config = deepcopy(context["config"])
    for key in ("datadir","db_url","bot_name","strategy_path","user_data_dir","logfile"):
        config.pop(key,None)
    identity = {"version":"R53-local-dev-single-arm-v1", "mechanism_semantic_sha256":semantic,
        "rule":{k:LOCAL_RULE[k] for k in ("mechanism","lookback_hours","maximum_hold_hours",
                "stoploss","minimal_roi","timeframe","pair","stages")}, "execution_config":config,
        "timerange":context["manifest"]["identity"]["timerange"],
        "data_sha256":context["data_sha256"], "engine":"2026.9"}
    if context.get("public_market_metadata_sha256"):
        identity["public_market_metadata_sha256"] = context["public_market_metadata_sha256"]
    return identity


def _local_binding(context):
    return {"input_version":context["input_version"],"config_sha256":S.file_hash(context["config_path"]),
            "evaluation_sha256":S.digest(context["rules"])}


def historical_base(root,state):
    path = C._safe(root,"freeze/local_trial_base.json")
    marker = S.load(path,{})
    if (type(marker) is not dict or set(marker) != {"schema_version","kind","jobs_sha256","original_jobs"}
            or type(marker.get("schema_version")) is not int or marker["schema_version"] != 1
            or marker.get("kind") != "PRESERVED_ORIGINAL95" or type(marker.get("original_jobs")) is not int
            or marker["original_jobs"] != 95 or not isinstance(marker.get("jobs_sha256"),str)
            or not H.HEX.fullmatch(marker["jobs_sha256"])):
        raise ValueError("local_original95_base_required_not_reset")
    jobs = state.get("supply",{}).get("jobs",[])
    if (len(jobs) < 95 or S.digest(jobs[:95]) != marker["jobs_sha256"]
            or any(j.get("status") not in {"LOCAL_RESULT_READY","HISTORY_RETEST","FAILED","PACKAGED"} for j in jobs[:95])):
        raise ValueError("local_original95_preimage_changed")
    return {"manifest_sha256":S.file_hash(path),"jobs_sha256":marker["jobs_sha256"],"original_jobs":95}


def trial_counts(root):
    state = S.load(Path(root)/"state/continuation.json",{})
    historical_base(root,state)
    jobs = state["supply"]["jobs"]
    return {"global_total_trials":"UNKNOWN_NOT_RESET","historical95_trials":95,
        "local_dev_trials":sum(bool(j.get("local_plan_id")) for j in jobs),
        "local_logical_jobs":len(jobs),"hub_results_additive":False}


def preregister_local(root, input_version):
    """Explicit pre-outcome entry; never called automatically by iteration.

    The deployment owner freezes the input before calling this existing plan
    contract adapter. It does not grant permission to execute, sign, upload or qualify.
    """
    root = Path(root)
    with S.lock(root/"state/.core-write.lock"):
        state = S.state_locked(root)
        baseline = historical_base(root,state)
        context = local_context(root, input_version)
        identity = _local_identity(context)
        plan_id = S.digest(identity)
        source = LOCAL_SOURCE.format(name="QFThinD24"+plan_id[:16])
        value = {"plan_id":plan_id, "identity":identity, "binding":_local_binding(context),
                 "historical_base":baseline,"global_total_trials":"UNKNOWN_NOT_RESET","declared_before_execution":True,
                 "strategy_source":source,"strategy_sha256":S.digest(source.encode())}
        relative = "freeze/continuing/"+plan_id+".json"
        raw = S.canonical(value)+b"\n"
        pointer = state.get("local_development")
        if pointer is not None and pointer.get("plan_id") != plan_id:
            raise ValueError("local_previous_trial_must_remain_frozen")
        if pointer is not None:
            # A new engineering provenance/format for identical economics is
            # an alias of the original trial, never another attempt or ID.
            local_plan(root,state)
            return {"state":pointer["state"],"plan_id":plan_id,"manifest":pointer["manifest"],"trial_counts":trial_counts(root)}
        if pointer is None:
            if len(state["supply"]["jobs"]) != 95:
                raise ValueError("local_existing_unbound_trial_no_new_id")
            # Read source identities, never return/profit metrics. Unknown
            # global history is not an empty trial registry or a first claim.
            if H.candidate_identity_key(LOCAL_RULE["pair"], identity["mechanism_semantic_sha256"]) in C._seen(root, state["supply"]["jobs"]):
                raise ValueError("local_mechanism_already_attempted")
        path = C._safe(root,relative)
        if path.exists():
            state["local_development"] = {"plan_id":plan_id,"manifest":relative,
                "manifest_sha256":S.file_hash(path),"state":"PREDECLARED_NOT_EXECUTED"}
            local_plan(root,state)
            S.save_state(root,state)
            return {"state":"PREDECLARED_NOT_EXECUTED","plan_id":plan_id,"manifest":relative,"trial_counts":trial_counts(root)}
        S.exclusive(path, raw)
        if pointer is None:
            state["local_development"] = {"plan_id":plan_id, "manifest":relative,
                "manifest_sha256":S.digest(raw), "state":"PREDECLARED_NOT_EXECUTED"}
            S.save_state(root, state)
        return {"state":state["local_development"]["state"], "plan_id":plan_id, "manifest":relative,"trial_counts":trial_counts(root)}


def local_plan(root, state):
    pointer = state.get("local_development")
    if pointer is None:
        return None
    if (type(pointer) is not dict or type(pointer.get("plan_id")) is not str
            or not H.HEX.fullmatch(pointer["plan_id"])
            or pointer.get("manifest") != "freeze/continuing/"+pointer["plan_id"]+".json"):
        raise ValueError("local_plan_pointer")
    path = C._safe(root, pointer["manifest"])
    if S.file_hash(path) != pointer.get("manifest_sha256"):
        raise ValueError("local_plan_original_changed")
    plan = S.load(path)
    source = plan.get("strategy_source")
    if (type(source) is not str or len(source.encode()) > 50_000
            or S.digest(source.encode()) != plan.get("strategy_sha256")
            or H.mechanism_semantic_hash(source) != plan["identity"]["mechanism_semantic_sha256"]
            or [n.name for n in ast.parse(source).body if isinstance(n,ast.ClassDef)] != ["QFThinD24"+pointer["plan_id"][:16]]):
        raise ValueError("local_frozen_strategy_original_changed")
    context = local_context(root, plan["binding"]["input_version"])
    if (plan.get("declared_before_execution") is not True
            or plan.get("plan_id") != pointer["plan_id"]
            or plan.get("historical_base") != historical_base(root,state)
            or S.digest(plan["identity"]) != pointer["plan_id"]
            or plan["identity"] != _local_identity(context) or plan["binding"] != _local_binding(context)):
        raise ValueError("local_plan_input_or_rule_changed")
    return plan


def local_replenish(root):
    """One local reservation in the original loop, using its original writer.

    The small intent is durable before source/batch emission. Re-entry finishes
    those same bytes or returns the same job; it never allocates another trial.
    """
    root = Path(root)
    with S.lock(root/"state/.core-write.lock"):
        state = S.state_locked(root)
        if state["supply"].get("pending_batch"):
            raise BlockingIOError("local_foreign_batch_intent")
        plan = local_plan(root, state)
        if plan is None:
            return []
        key, identity = plan["plan_id"], plan["identity"]
        matched = [j for j in state["supply"]["jobs"] if j.get("local_plan_id") == key]
        if len(matched) > 1:
            raise ValueError("local_duplicate_job")
        if matched:
            return matched if matched[0]["status"] == "RESERVED" else []
        pointer = state["local_development"]
        intent = pointer.get("pending")
        param = "D24"+key[:16]
        source = plan["strategy_source"].encode()
        if intent is None:
            if any(j.get("status") not in {"LOCAL_RESULT_READY", "HISTORY_RETEST", "PACKAGED", "FAILED"}
                   for j in state["supply"]["jobs"]):
                raise BlockingIOError("local_foreign_or_unknown_work")
            numbers = [int(p.stem[5:]) for p in (root/"freeze").glob("batch*.json") if re.fullmatch(r"batch\d+", p.stem)]
            number = max(numbers+[9])+1
            items = [int(j["item"]) for j in state["supply"]["jobs"]]
            items += [int(p.name) for p in (root/"items").glob("*") if p.is_dir() and p.name.isascii() and p.name.isdigit()]
            job = dict(local_job_fields(plan), item=str(max(items+[0])+1),
                batch_id="B"+str(number), status="RESERVED", reserved_at=S.now())
            batch = {"batch_id":job["batch_id"], "generator":"R53_LOCAL_SINGLE_FROZEN_INPUT",
                "declared_before_execution":True, "local_plan_id":key, "candidates":[job],
                "selection_rule":"ONE_PREDECLARED_DEV_ARM_NO_HOLDOUT", "budget":{"single_job":True,"max_items_per_batch":1}}
            intent = {"job":job,"batch":batch}
            # The control file has a 524288-byte hard ceiling. Leave space for
            # this one result's control metadata before admitting a child.
            if len(S.canonical(state))+len(S.canonical(intent))+32768 > S.MAX_STATE:
                raise BlockingIOError("local_control_capacity_before_claim")
            pointer["pending"] = intent
            S.save_state(root, state)
        job, batch = intent["job"], intent["batch"]
        if (any(job.get(k) != v for k,v in local_job_fields(plan).items())
                or job.get("status") != "RESERVED" or type(job.get("item")) is not str
                or not re.fullmatch(r"[1-9][0-9]{0,11}",job["item"])
                or type(job.get("batch_id")) is not str or not re.fullmatch(r"B[1-9][0-9]{0,11}",job["batch_id"])
                or batch.get("generator") != "R53_LOCAL_SINGLE_FROZEN_INPUT"
                or batch.get("declared_before_execution") is not True
                or batch.get("local_plan_id") != key or batch.get("candidates") != [job]
                or batch.get("batch_id") != job.get("batch_id")):
            raise ValueError("local_reservation_intent_changed")
        S.exclusive(C._safe(root,"strategies/qfthin_"+param.lower()+".py"),source)
        S.exclusive(C._safe(root,"freeze/batch"+job["batch_id"][1:]+".json"),S.canonical(batch)+b"\n")
        state["supply"]["jobs"].append(job)
        state["supply"]["last_batch"] = job["batch_id"]
        pointer.pop("pending")
        pointer["state"] = "RESERVED"
        S.save_state(root, state)
        return [job]


def local_job_fields(plan):
    key, identity = plan["plan_id"], plan["identity"]
    param = "D24"+key[:16]
    fields = {"candidate_hash":key,"local_plan_id":key,"attempt_id":key[:32],"param_id":param,
        "input_version":plan["binding"]["input_version"],"stage":"IS","timerange":identity["timerange"],
        "strategy_sha256":plan["strategy_sha256"],
        "data_sha256":identity["data_sha256"],"config_sha256":plan["binding"]["config_sha256"],
        "evaluation_sha256":plan["binding"]["evaluation_sha256"],
        "mechanism_semantic_sha256":identity["mechanism_semantic_sha256"],
        "research_purpose":"DEV_ONLY","historical_dedup":"UNKNOWN","first_discovery_countable":False,
        "formal_qualification":"NOT_EVALUATED","lookahead":"UNKNOWN","recursive":"UNKNOWN"}
    fields.update(global_total_trials="UNKNOWN_NOT_RESET",historical95_trials=95)
    if identity.get("public_market_metadata_sha256"):
        fields["public_market_metadata_sha256"] = identity["public_market_metadata_sha256"]
    return fields


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Explicit local DEV_ONLY pre-outcome registration; no execution")
    parser.add_argument("--root",required=True)
    parser.add_argument("--preregister-local",required=True,metavar="FROZEN_INPUT_VERSION")
    args = parser.parse_args()
    print(json.dumps(preregister_local(args.root,args.preregister_local),sort_keys=True))
