"""Optional frozen-plan adapter; no execution, scheduler, signer or uploader.

The original writer freezes one DEV_ONLY arm and preserves the original95.
Runtime execution/adoption is a separate reviewed interface, absent here.
"""
import ast
import json
import math
import os
from pathlib import Path
import re
import continuing_plan as C
import supply_core as S
H = C.H


def execution_config(cfg):
    """Closed recursive schema; transport/paths never become economic identity.

    The frozen-input writer copies a config, it does not sanitize it. Unknown
    nonempty fields therefore fail here before any persistent local write.
    """
    pricing = {"order_book_top":int,"price_side":str,"use_order_book":bool}
    transport = {"enableRateLimit":bool,"options":{"fetchMarkets":{"types":[str]}},
                 "urls":{"api":{"fapiPublic":str}}}
    schema = {"dry_run":bool,"trading_mode":str,"margin_mode":str,"timeframe":str,
        "stake_currency":str,"max_open_trades":int,"dry_run_wallet":(int,float),
        "available_capital":(int,float),"stake_amount":(int,float),"fee":(int,float),
        "tradable_balance_ratio":(int,float),"exchange":{"name":str,"pair_whitelist":[str],
            "skip_pair_validation":bool,"ccxt_config":transport},
        "entry_pricing":pricing,"exit_pricing":pricing,"pairlists":[{"method":str}],
        "unfilledtimeout":{"entry":int,"exit":int},"datadir":str,"db_url":str,
        "bot_name":str,"strategy_path":str,"user_data_dir":str,"logfile":str,
        "dataformat_ohlcv":str,"dataformat_trades":str,"internals":{"process_throttle_secs":int},
        "force_entry_enable":bool,"initial_state":str}
    def checked(value, shape):
        if type(shape) is dict:
            if type(value) is not dict:raise ValueError("local_config_type")
            result = {}
            for key,item in value.items():
                if key not in shape:
                    if item is not None and item != "" and item != [] and item != {}:
                        raise ValueError("local_config_unknown_nonempty")
                    continue
                result[key] = checked(item,shape[key])
            return result
        if type(shape) is list:
            if type(value) is not list:raise ValueError("local_config_type")
            return [checked(item,shape[0]) for item in value]
        types = shape if type(shape) is tuple else (shape,)
        if type(value) not in types or (type(value) is float and not math.isfinite(value)):
            raise ValueError("local_config_type")
        return value
    clean = checked(cfg,schema)
    economic = ("dry_run","trading_mode","margin_mode","timeframe","stake_currency",
        "max_open_trades","dry_run_wallet","available_capital","stake_amount","fee",
        "tradable_balance_ratio","entry_pricing","exit_pricing","pairlists","unfilledtimeout")
    if any(key not in clean for key in economic) or not {"name","pair_whitelist","skip_pair_validation"} <= set(clean.get("exchange",{})):
        raise ValueError("local_config_required")
    if (clean["exchange"]["name"] != "binance" or clean["stake_currency"] != "USDT"
            or clean["exchange"]["skip_pair_validation"] is not True
            or clean["pairlists"] != [{"method":"StaticPairList"}]
            or any(clean[k] != {"order_book_top":1,"price_side":"same","use_order_book":True}
                   for k in ("entry_pricing","exit_pricing"))
            or set(clean["unfilledtimeout"]) != {"entry","exit"}
            or any(v <= 0 for v in clean["unfilledtimeout"].values())
            or any(clean[k] <= 0 for k in ("dry_run_wallet","available_capital","stake_amount"))
            or not 0 <= clean["fee"] <= .1 or not 0 < clean["tradable_balance_ratio"] <= 1):
        raise ValueError("local_config_economic_scope")
    ccxt = clean["exchange"].get("ccxt_config")
    if ccxt is not None and ccxt != {"enableRateLimit":True,"options":{"fetchMarkets":{"types":["linear"]}},
            "urls":{"api":{"fapiPublic":"http://qf-public-egress:8080/https://fapi.binance.com/fapi/v1"}}}:
        raise ValueError("local_config_transport_scope")
    if (clean.get("force_entry_enable",False) is not False or clean.get("initial_state","running") != "running"
            or any(clean.get(k,"json") != "json" for k in ("dataformat_ohlcv","dataformat_trades"))
            or ("internals" in clean and clean["internals"] != {"process_throttle_secs":5})):
        raise ValueError("local_config_execution_scope")
    result = {key:clean[key] for key in economic}
    for key in ("dry_run_wallet","available_capital","stake_amount","fee","tradable_balance_ratio"):
        result[key] = float(result[key])
    result["exchange"] = {key:clean["exchange"][key] for key in ("name","pair_whitelist","skip_pair_validation")}
    return result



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
    "purpose": "DEVELOPMENT_ONLY", "historical_dedup": "UNKNOWN", "first_discovery_countable": False,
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
    execution_config(cfg)
    metadata = public_input_pin(root)
    if metadata:
        context["public_market_metadata_sha256"] = metadata
    return context


def _local_identity(context):
    # Engineering commits, comments, time, iteration counters and nonces are
    # deliberately absent. Re-entry cannot make the same economic trial new.
    semantic = H.mechanism_semantic_hash(LOCAL_SOURCE.format(name="FrozenLocalIdentity"))
    identity = {"version":"R53-local-dev-single-arm-v1", "mechanism_semantic_sha256":semantic,
        "rule":{k:LOCAL_RULE[k] for k in ("mechanism","lookback_hours","maximum_hold_hours",
                "stoploss","minimal_roi","timeframe","pair","stages")}, "execution_config":execution_config(context["config"]),
        "timerange":context["manifest"]["identity"]["timerange"],
        "data_sha256":context["data_sha256"], "engine":"2026.9"}
    if context.get("public_market_metadata_sha256"):
        identity["public_market_metadata_sha256"] = context["public_market_metadata_sha256"]
    return identity


def _local_binding(context):
    return {"input_version":context["input_version"],"config_sha256":S.file_hash(context["config_path"]),
            "evaluation_sha256":S.digest(context["rules"])}


# Only package lifecycle metadata may change. Original result/exit/source/input
# bytes remain bound; this is not a reset to a new local historical namespace.
HISTORY_LIFECYCLE = {"status","packaged_at","delivery_kind","manifest_sha256",
    "pack_error","pack_attempts","next_pack_attempt_epoch"}
HISTORY_NEXT = {"LOCAL_RESULT_READY":{"LOCAL_RESULT_READY","PACKAGED"},
    "HISTORY_RETEST":{"HISTORY_RETEST","LOCAL_RESULT_READY","FAILED","PACKAGED"},
    "FAILED":{"FAILED"},"PACKAGED":{"PACKAGED"}}


def historical_identity(jobs):
    return [{k:v for k,v in job.items() if k not in HISTORY_LIFECYCLE} for job in jobs[:95]]


def historical_base(root,state,*,observe=False):
    path = C._safe(root,"freeze/local_trial_base.json")
    marker = S.load(path,{})
    if (type(marker) is not dict or set(marker) != {"schema_version","kind","jobs_sha256",
            "identity_sha256","original_jobs","initial_statuses"}
            or type(marker.get("schema_version")) is not int or marker["schema_version"] != 2
            or marker.get("kind") != "PRESERVED_ORIGINAL95" or type(marker.get("original_jobs")) is not int
            or marker["original_jobs"] != 95 or any(type(marker.get(k)) is not str
                or not H.HEX.fullmatch(marker[k]) for k in ("jobs_sha256","identity_sha256"))):
        raise ValueError("local_original95_base_required_not_reset")
    jobs = state.get("supply",{}).get("jobs",[])
    initial = marker["initial_statuses"]
    if (len(jobs) < 95 or S.digest(historical_identity(jobs)) != marker["identity_sha256"]
            or type(initial) is not list or len(initial) != 95
            or any(type(x) is not str or x not in HISTORY_NEXT for x in initial)):
        raise ValueError("local_original95_preimage_changed")
    status_path = C._safe(root,"state/local_original95_status.json")
    if status_path.exists():
        if status_path.stat().st_size > 16384:raise ValueError("local_original95_status_bound")
        floor = S.load(status_path)
        if (type(floor) is not dict or set(floor) != {"schema_version","identity_sha256","statuses"}
                or type(floor.get("schema_version")) is not int or floor["schema_version"] != 1
                or floor.get("identity_sha256") != marker["identity_sha256"]):
            raise ValueError("local_original95_status_identity")
        statuses = floor["statuses"]
    else:
        if state.get("local_development") is not None:
            raise ValueError("local_original95_status_missing_no_reset")
        statuses = initial
    current = [job.get("status") for job in jobs[:95]]
    if (type(statuses) is not list or len(statuses) != 95
            or any(type(old) is not str or old not in HISTORY_NEXT or type(new) is not str
                or new not in HISTORY_NEXT[old] for old,new in zip(statuses,current))
            or any(old not in HISTORY_NEXT[start] for start,old in zip(initial,statuses))):
        raise ValueError("local_original95_status_regression_or_unknown")
    if observe and (not status_path.exists() or current != statuses):
        # Caller owns the original core-write lock. Keep this bounded control
        # floor outside the research journal; it is not a trial or work queue.
        S.atomic(status_path,{"schema_version":1,"identity_sha256":marker["identity_sha256"],"statuses":current})
    return {"manifest_sha256":S.file_hash(path),"jobs_sha256":marker["jobs_sha256"],
            "identity_sha256":marker["identity_sha256"],"original_jobs":95}


def local_identifiers(root,state):
    """Read-only high water, NOT a reservation. B must reread under core lock."""
    def number(value,pattern):
        if type(value) is not str or not re.fullmatch(pattern,value):
            raise ValueError("local_prior_number_identity")
        return int(value[1:] if value.startswith("B") else value)
    jobs = state["supply"]["jobs"]
    batches = [9]+[number(j["batch_id"],r"B[1-9][0-9]{0,11}") for j in jobs if j.get("batch_id") is not None]
    if state["supply"].get("last_batch") is not None:
        batches.append(number(state["supply"]["last_batch"],r"B[1-9][0-9]{0,11}"))
    for path in (Path(root)/"freeze").glob("batch*.json"):
        if re.fullmatch(r"batch[1-9][0-9]{0,11}\.json",path.name):
            C._safe(root,str(path.relative_to(root)))
            batches.append(int(path.stem[5:]))
    items = [0]+[number(j["item"],r"[1-9][0-9]{0,11}") for j in jobs]
    for path in (Path(root)/"items").glob("*"):
        if path.is_dir() and path.name.isascii() and path.name.isdigit():
            C._safe(root,str(path.relative_to(root)));items.append(number(path.name,r"[1-9][0-9]{0,11}"))
    ledger = C._safe(root,"records/qfthin_research.jsonl")
    if ledger.exists():
        with ledger.open("rb") as stream:raw = stream.read(8_000_001)
        if len(raw) > 8_000_000:raise ValueError("local_prior_ledger_bound")
        for line in raw.splitlines():
            row = json.loads(line)
            if type(row) is not dict:raise ValueError("local_prior_ledger_schema")
            if row.get("classification") == "RESEARCH_ITEM":
                item = row.get("item")
                if type(item) is int:item = str(item)
                items.append(number(item,r"[1-9][0-9]{0,11}"))
    return {"batch_high_water":max(batches),"item_high_water":max(items),"reservation":False}


def _unbound_local_originals(root,relative):
    for source in (Path(root)/"strategies").glob("qfthin_d24*.py"):
        C._safe(root,str(source.relative_to(root)))
        raise ValueError("local_orphan_source_requires_reconciliation")
    for path in (Path(root)/"freeze/continuing").glob("*.json"):
        C._safe(root,str(path.relative_to(root)))
        if path.stat().st_size > 100_000:raise ValueError("local_unbound_plan_bound")
        value = S.load(path,{})
        if str(value.get("identity",{}).get("version","")).startswith("R53-local-dev-single-arm-"):
            if not C._safe(root,"state/local_original95_status.json").is_file():
                raise ValueError("local_original95_status_missing_no_reset")
            # An exact same freeze-only crash may recover its pointer. Never
            # turn an earlier economics/projection/window into a fresh trial.
            if str(path.relative_to(root)) != relative:
                raise ValueError("local_unbound_plan_requires_reconciliation")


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
    # Validate even before creating the original lock-file. Recheck under the
    # lock, since successful preflight is not authority over later file bytes.
    local_context(root,input_version)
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
            frozen = local_plan(root,state)
            historical_base(root,state,observe=True)
            return _registration(root,pointer,frozen["binding"]["input_version"],input_version)
        if pointer is None:
            if len(state["supply"]["jobs"]) != 95:
                raise ValueError("local_existing_unbound_trial_no_new_id")
            # Read source identities, never return/profit metrics. Unknown
            # global history is not an empty trial registry or a first claim.
            if H.candidate_identity_key(LOCAL_RULE["pair"], identity["mechanism_semantic_sha256"]) in C._seen(root, state["supply"]["jobs"]):
                raise ValueError("local_mechanism_already_attempted")
        _unbound_local_originals(root,relative)
        path = C._safe(root,relative)
        historical_base(root,state,observe=True)
        if path.exists():
            state["local_development"] = {"plan_id":plan_id,"manifest":relative,
                "manifest_sha256":S.file_hash(path),"state":"PREDECLARED_NOT_EXECUTED"}
            local_plan(root,state)
            S.save_state(root,state)
            return _registration(root,state["local_development"],input_version,input_version)
        S.exclusive(path, raw)
        if pointer is None:
            state["local_development"] = {"plan_id":plan_id, "manifest":relative,
                "manifest_sha256":S.digest(raw), "state":"PREDECLARED_NOT_EXECUTED"}
            S.save_state(root, state)
        return _registration(root,state["local_development"],input_version,input_version)


def _registration(root,pointer,bound,requested):
    return {"state":pointer["state"],"plan_id":pointer["plan_id"],"manifest":pointer["manifest"],
        "bound_input_version":bound,"requested_input_version":requested,
        "alias_of_existing":bound != requested,"trial_counts":trial_counts(root)}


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
    """A never emits a job into the legacy executable queue.

    RESERVED would be claimed by legacy Loop; LOCAL_RESERVED is incompatible
    with existing C/L0/slot readers. Execution B must close its real interface
    before any allocation/emission. No alternate queue or false terminal state.
    """
    raise ValueError("local_execution_interface_not_reviewed_no_emission")


def local_job_fields(plan):
    key, identity = plan["plan_id"], plan["identity"]
    param = "D24"+key[:16]
    fields = {"candidate_hash":key,"local_plan_id":key,"attempt_id":key[:32],"param_id":param,
        "input_version":plan["binding"]["input_version"],"stage":"IS","timerange":identity["timerange"],
        "strategy_sha256":plan["strategy_sha256"],
        "data_sha256":identity["data_sha256"],"config_sha256":plan["binding"]["config_sha256"],
        "evaluation_sha256":plan["binding"]["evaluation_sha256"],
        "mechanism_semantic_sha256":identity["mechanism_semantic_sha256"],
        "continuing_plan_id":key,"research_purpose":"DEVELOPMENT_ONLY","historical_dedup":"UNKNOWN","first_discovery_countable":False,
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
