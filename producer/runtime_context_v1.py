"""Frozen development inputs, original queue binding and unsigned execution."""
import ast
import json
import math
import os
from pathlib import Path
import re
import continuing_plan as C
import supply_core as S
H = C.H
NATIVE_OWNER_SHA256 = "710225a91d50aad765ed4163fff1a579c7a252765d1a43194d868de68e86224e"
NATIVE_CA_SHA256 = "a2505b71aac3eaf562e59c25b208ea0df7927f83286ec6257d8852f096803c11"
NATIVE_H9_PROFILE = "R55_NATIVE_H9_ETH_TEST_V1"
NATIVE_H9_HISTORICAL_RUNNER_SHA256 = "96f17a6d10afb0da5b534dd6b162a40769b1e67098e4774b258fb5d9bbde0cf3"
NATIVE_BASELINE = {"result_sha256": "b9d6164bf791a1a7ea19fec6f863d4ac502c5baa2edbbb78cff70ebf58f51c38",
                   "trial_prefix_sha256": "ba822d138f3c932fe4d3b65c559dc6b8031eea2697cbf6031ba6bec88ac4770f",
                   "trial_prefix_bytes": 653}


def native_mode():
    return os.environ.get("QF_NATIVE_TEST_RESIDENT") == "1"

def configured_engine():
    from producer.node_runtime_v1 import LOCAL_ENGINES

    image = os.environ.get("QF_NATIVE_ENGINE_IMAGE", ENGINE_IMAGE)
    if image not in LOCAL_ENGINES:
        raise ValueError("local_fixed_host_source_or_engine_pin")
    return image, LOCAL_ENGINES[image]


def native_policy(root):
    """A fixed local TEST adoption declaration; never a Host/Main identity proof."""
    if not native_mode():
        raise ValueError("native_explicit_mode_required")
    path = C._safe(root, "freeze/native_test_adoption.json")
    if not path.is_file() or path.stat().st_size > 8192:
        raise ValueError("native_fixed_policy_required")
    raw = path.read_bytes()
    if S.digest(raw) != os.environ.get("QF_NATIVE_TEST_POLICY_SHA256"):
        raise ValueError("native_policy_pin")
    value = json.loads(raw)
    fixed = {"schema_version": 1, "mode": "TEST", "live": False,
             "producer_id": "research-01", "owner_sha256": NATIVE_OWNER_SHA256,
             "hub": "https://47.239.19.85:18080", "ca_sha256": NATIVE_CA_SHA256,
             "engine_manifest_digest": configured_engine()[1]["manifest_digest"]}
    if (type(value) is not dict or set(value) not in (set(fixed) | {"source_manifest_sha256"},
            set(fixed) | {"source_manifest_sha256","configured_test"})
            or any(type(value.get(k)) is not type(v) or value[k] != v for k,v in fixed.items())
            or value.get("source_manifest_sha256") != S.file_hash(C._safe(root,"NODE_SOURCE_MANIFEST.json"))
            or value["source_manifest_sha256"] != os.environ.get("QF_NODE_SOURCE_MANIFEST_SHA256")):
        raise ValueError("native_TEST_policy_scope")
    if 'configured_test' in value:
        from analysis_gate_v1 import configured_test_policy
        configured_test_policy(value['configured_test'])
    return value


def local_pointer(state):
    if native_mode():
        return state.get("native_test", {}).get("active_plan")
    return state.get("local_development")


def execution_config(cfg, *, input_manifest=None):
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
    import input_versions as I
    startup_override = input_manifest is not None and I.native_preheat(input_manifest)
    if startup_override:
        schema['startup_candle_count'] = int
        if (type(cfg.get('startup_candle_count')) is not int
                or cfg['startup_candle_count'] != input_manifest['identity']['preheat_completion']['effective_startup_candle_count']):
            raise ValueError('local_config_startup_override')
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
    if startup_override:
        result['startup_candle_count'] = clean['startup_candle_count']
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
    if context.get("research_configuration") is not None:
        execution_config(context["config"], input_manifest=context["manifest"])
        metadata = public_input_pin(root)
        if metadata:context["public_market_metadata_sha256"] = metadata
        return context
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
    if (start-timedelta(days=I.preheat_days(context['manifest'])) <= I.day(H.OLD_OOS.split("-")[1]) or start >= end
            or end > datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
            or end-start < timedelta(days=2) or end-start > timedelta(days=29)
            or rules["ranges"]["in_sample"] != interval
            or rules["ranges"]["out_of_sample_reserved"] != H.OLD_OOS
            or cfg.get("timeframe") != "1h" or cfg.get("dry_run") is not True
            or cfg.get("trading_mode") != "futures" or cfg.get("margin_mode") != "isolated"
            or cfg.get("max_open_trades") != 1
            or cfg.get("exchange", {}).get("pair_whitelist") != [LOCAL_RULE["pair"]]
            or identity.get("scope") not in {"R53-native-closed-input-v1", "R40-new-closed-input-v1"}
            or rules.get("engine",{}).get("version_expected") != (
                "2026.10" if native_mode() and identity.get("native_profile") == I.NATIVE_PROFILE else "2026.9")
            or set(context["data_sha256"]) != set(S.DATA_NAMES)):
        raise ValueError("local_frozen_input_scope")
    for name in S.DATA_NAMES:
        I.validate_data(Path(cfg["datadir"])/"futures"/name, name, context['manifest'])
    execution_config(cfg, input_manifest=context['manifest'])
    metadata = public_input_pin(root)
    if metadata:
        context["public_market_metadata_sha256"] = metadata
    return context


def _local_identity(context):
    # Engineering commits, comments, time, iteration counters and nonces are
    # deliberately absent. Re-entry cannot make the same economic trial new.
    semantic = H.mechanism_semantic_hash(LOCAL_SOURCE.format(name="FrozenLocalIdentity"))
    profile = context["manifest"]["identity"].get("native_profile", {})
    identity = {"version":"R53-local-dev-single-arm-v1", "mechanism_semantic_sha256":semantic,
        "rule":{k:LOCAL_RULE[k] for k in ("mechanism","lookback_hours","maximum_hold_hours",
                "stoploss","minimal_roi","timeframe","pair","stages","holdout",
                "formal_qualification","funding_evidence")}, "execution_config":execution_config(context["config"], input_manifest=context['manifest']),
        "timerange":context["manifest"]["identity"]["timerange"],
        "data_sha256":context["data_sha256"], "engine":profile.get("engine", "2026.10"),
        "engine_manifest_digest":profile.get("manifest_digest", ENGINE_IMAGE.split("@", 1)[1])}
    if context.get("public_market_metadata_sha256"):
        identity["public_market_metadata_sha256"] = context["public_market_metadata_sha256"]
    return identity


def _local_binding(context):
    value = {"input_version":context["input_version"],"config_sha256":S.file_hash(context["config_path"]),
             "evaluation_sha256":S.digest(context["rules"])}
    if context.get("native_h9_version"):
        value["native_h9_version"] = context["native_h9_version"]
    return value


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
            or any(type(x) is not str or x not in HISTORY_NEXT for x in initial)
            or any(any(k in j for k in ("pair_context_id","pair_context_manifest_sha256","cost_context","historical_version")) for j in jobs[:95])):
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
                 "strategy_source":source,"strategy_sha256":S.digest(source.encode()),
                 "continuing_plan_id":plan_id,"research_purpose":"DEVELOPMENT_ONLY",
                 "first_discovery_countable":False,"historical_dedup":"UNKNOWN"}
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
            existing = S.load(path)
            if ({k:v for k,v in existing.items() if k != "binding"}
                    != {k:v for k,v in value.items() if k != "binding"}):
                raise ValueError("local_unbound_plan_requires_reconciliation")
            state["local_development"] = {"plan_id":plan_id,"manifest":relative,
                "manifest_sha256":S.file_hash(path),"state":"PREDECLARED_NOT_EXECUTED"}
            frozen = local_plan(root,state)
            S.save_state(root,state)
            return _registration(root,state["local_development"],frozen["binding"]["input_version"],input_version)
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
    if native_mode():
        return native_active_plan(root, state)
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
    if (type(source) is not str or not source
            or S.digest(source.encode()) != plan.get("strategy_sha256")
            or H.mechanism_semantic_hash(source) != plan["identity"]["mechanism_semantic_sha256"]
            or [n.name for n in ast.parse(source).body if isinstance(n,ast.ClassDef)] != ["QFThinD24"+pointer["plan_id"][:16]]):
        raise ValueError("local_frozen_strategy_original_changed")
    context = local_context(root, plan["binding"]["input_version"])
    if (plan.get("research_purpose") != "DEVELOPMENT_ONLY"
            or plan.get("continuing_plan_id") != pointer["plan_id"]
            or plan.get("first_discovery_countable") is not False
            or plan.get("historical_dedup") != "UNKNOWN"
            or plan.get("global_total_trials") != "UNKNOWN_NOT_RESET"
            or plan.get("declared_before_execution") is not True
            or plan.get("plan_id") != pointer["plan_id"]
            or plan.get("historical_base") != historical_base(root,state)
            or S.digest(plan["identity"]) != pointer["plan_id"]
            or plan["identity"] != _local_identity(context) or plan["binding"] != _local_binding(context)):
        raise ValueError("local_plan_input_or_rule_changed")
    return plan


def bootstrap_native(root):
    """Append an explicit migration observation, preserving original96 and D24."""
    root = Path(root)
    require_mode(root);native_policy(root)
    with S.lock(root/"state/.core-write.lock"):
        state = S.state_locked(root)
        historical_base(root,state)
        jobs = state["supply"]["jobs"]
        ledger = C._safe(root,"records/qfthin_research.jsonl")
        if not ledger.is_file():
            raise ValueError("native_trial_prefix_required")
        with ledger.open('rb') as stream:prefix = stream.read(NATIVE_BASELINE["trial_prefix_bytes"])
        original = C._safe(root,"items/10033/result.json")
        if (len(jobs) < 96 or jobs[95].get("item") != "10033"
                or jobs[95].get("status") != "LOCAL_RESULT_READY"
                or jobs[95].get("result_sha256") != NATIVE_BASELINE["result_sha256"]
                or S.file_hash(original) != jobs[95]["result_sha256"]
                or S.digest(prefix) != NATIVE_BASELINE["trial_prefix_sha256"]
                or state.get("local_development",{}).get("plan_id") != jobs[95].get("local_plan_id")):
            raise ValueError("native_original96_or_trial_changed")
        baseline = {"jobs96_sha256": S.digest(jobs[:96]),
                    "local_development_sha256": S.digest(state["local_development"]),
                    "original_trial_prefix_sha256": S.digest(prefix),
                    "original_trial_prefix_bytes": NATIVE_BASELINE["trial_prefix_bytes"]}
        book = state.get("native_test")
        if book is None:
            if len(jobs) != 96 or ledger.stat().st_size != NATIVE_BASELINE["trial_prefix_bytes"]:
                raise ValueError("native_unbound_existing_work_inspect")
            book = {"schema_version": 1, "mode": "TEST", "live": False,
                    "bootstrap": baseline, "active_plan": None,
                    "observation": "ORIGINAL96_PRESERVED;10033_COMPLETE_NOT_RERUN"}
            S.exclusive(C._safe(root,"records/native-bootstrap/continuation.before.json"),
                        C._safe(root,"state/continuation.json").read_bytes())
            state["native_test"] = book
            S.save_state(root,state)
        elif (type(book) is not dict or type(book.get("schema_version")) is not int or book["schema_version"] != 1
                or book.get("mode") != "TEST" or book.get("live") is not False
                or book.get("bootstrap") != baseline):
            raise ValueError("native_bootstrap_changed_no_reset")
        return {"state": "NATIVE_BOOTSTRAP_PRESERVED", "original_jobs": 96,
                "original_trial_rows": 1, "new_job_reserved": False}


def native_active_plan(root,state):
    native_policy(root)
    pointer = local_pointer(state)
    if pointer is None:
        return None
    if (type(pointer) is not dict or not H.HEX.fullmatch(str(pointer.get("plan_id","")))
            or pointer.get("manifest") != "freeze/native_plans/"+pointer["plan_id"]+".json"):
        raise ValueError("native_plan_pointer")
    path = C._safe(root,pointer["manifest"])
    if S.file_hash(path) != pointer.get("manifest_sha256"):
        raise ValueError("native_plan_original_changed")
    plan = S.load(path)
    if plan.get("native_profile") == NATIVE_H9_PROFILE:
        context = native_h9_context(root, plan.get("native_h9_version"))
        if (plan != context["native_h9_plan"] or pointer["plan_id"] != plan["plan_id"]):
            raise ValueError("native_h9_active_plan_changed")
        return plan
    context = local_context(root,plan["binding"]["input_version"])
    from input_versions import NATIVE_PROFILE
    if plan.get('identity',{}).get('version') in (FRESH_VERSION, C.NODE_RESEARCH_VERSION):
        return _read_fresh_plan(root,state,pointer,plan,context)
    identity = _local_identity(context)
    source = LOCAL_SOURCE.format(name="QFThinD24"+pointer["plan_id"][:16])
    if (context["manifest"]["identity"].get("native_profile") != NATIVE_PROFILE
            or plan.get("plan_id") != pointer["plan_id"] or S.digest(identity) != pointer["plan_id"]
            or plan.get("identity") != identity or plan.get("binding") != _local_binding(context)
            or plan.get("strategy_source") != source or plan.get("strategy_sha256") != S.digest(source.encode())
            or plan.get("historical_base") != historical_base(root,state)
            or plan.get("declared_before_execution") is not True
            or plan.get("first_discovery_countable") is not False):
        raise ValueError("native_frozen_plan_changed")
    return plan


# Fixed original H9 ETH study, independently staged before execution. This is
# explicit Main maintenance, not a remote issuer or another research queue.
NATIVE_H9_DECLARATION_SHA256 = '543a03c75718ab2d8cdc4a4b346e2c09b3392156f826cbcd09b73f0746c613f7'
NATIVE_H9_INPUT_RECEIPT_SHA256 = 'ed090708f1fe04c82f576997613b2daec143254fd4e1b04c6155625fc44d3e17'
NATIVE_H9_DATA = {
    'ETH_USDT_USDT-1h-funding_rate.json': {'bytes':21561,'sha256':'5a95f0317631a12a5c8448f227bff3553fffdddbbeab3efb44ce71dfa55f0efb'},
    'ETH_USDT_USDT-1h-futures.json': {'bytes':391233,'sha256':'77d31241bf1a8e9f2243d37d14f8c99aa450aaec8b0e40952537c30a322575d7'},
    'ETH_USDT_USDT-1h-mark.json': {'bytes':430075,'sha256':'221ee65d89058b0bbe5a8975b85ad8e28ec672bfd61baaaa8652d140b59e72ba'}}


def _native_h9_arm_fields(arm):
    # Default fields MUST remain absent: the original10050 input/plan/source
    # identity is not a new trial when this explicit second arm is installed.
    if type(arm)is not str or arm not in ('trend_none','breakout_none','mean_reversion_none'):
        raise ValueError('native_h9_arm_not_frozen')
    from analysis_gate_v1 import native_h9_arm_fields
    return native_h9_arm_fields({'trend_none':'P1','breakout_none':'BO1','mean_reversion_none':'MR1'}[arm])


def _native_h9_strategy(arm):
    fields=_native_h9_arm_fields(arm)
    if not fields:
        return H.render_gated_strategy(S.render(H.frozen_row('trend'),'P1'),'trend',{'gate':'NONE'})
    if arm=='mean_reversion_none':
        return H.render_gated_strategy(S.render(H.frozen_row('mean_reversion'),'MR1'),'mean_reversion',{'gate':'NONE'})
    source=H.render_gated_strategy(S.render(H.frozen_row('breakout'),'BO1'),'breakout',{'gate':'NONE'})
    tree=ast.parse(source);classes=[n for n in tree.body if isinstance(n,ast.ClassDef)]
    if len(classes)!=1 or classes[0].name!='QFThinBO1':raise ValueError('native_h9_breakout_strategy_class')
    methods={n.name:n for n in classes[0].body if isinstance(n,ast.FunctionDef)}
    indicators=methods.get('populate_indicators')
    assignments=[] if indicators is None else [n for n in indicators.body if isinstance(n,ast.Assign)
        and len(n.targets)==1 and ast.dump(n.targets[0],include_attributes=False)==ast.dump(
            ast.parse('dataframe["atr"] = 0').body[0].targets[0],include_attributes=False)]
    # This is only the fixed, unconsumed output column. If the template gains
    # any atr read (signal, exit, risk or another indicator), refuse the arm.
    if (len(assignments)!=1
            or len([n for n in ast.walk(tree)if isinstance(n,ast.Constant)and n.value=='atr'])!=1
            or ast.dump(assignments[0].value,include_attributes=False)!=ast.dump(
                ast.parse('ta.ATR(dataframe, timeperiod=14)',mode='eval').body,include_attributes=False)):
        raise ValueError('native_h9_atr_not_proven_dead')
    indicators.body.remove(assignments[0])
    return ast.unparse(ast.fix_missing_locations(tree))+'\n'


def _native_h9_basis(root,arm='trend_none'):
    import copy
    fields=_native_h9_arm_fields(arm)
    cfg_path=C._safe(root,'config/qfthin_bt.json');rules_path=C._safe(root,'freeze/rules.json')
    cfg,rules=S.load(cfg_path),S.load(rules_path)
    if (rules.get('ranges',{}).get('in_sample')!=H.IS_RANGE
            or rules['ranges'].get('out_of_sample_reserved')!=H.OLD_OOS
            or cfg.get('timeframe')!='1h' or cfg.get('dry_run')is not True
            or cfg.get('trading_mode')!='futures' or cfg.get('margin_mode')!='isolated'
            or cfg.get('max_open_trades')!=1):
        raise ValueError('native_h9_original_economic_basis')
    execution_config(cfg)
    identity={'profile':NATIVE_H9_PROFILE,'pair':'ETH/USDT:USDT','timeframe':'1h',
        'timerange':H.IS_RANGE,'data_interval':'20250522-20260228','preheat_hours':240,
        'engine':'2026.10','engine_manifest_digest':ENGINE_IMAGE.split('@',1)[1],
        'data':NATIVE_H9_DATA,'basis':{'config_sha256':S.file_hash(cfg_path),
                                     'rules_sha256':S.file_hash(rules_path)},
        'declaration_sha256':NATIVE_H9_DECLARATION_SHA256,
        'input_receipt_sha256':NATIVE_H9_INPUT_RECEIPT_SHA256}
    identity.update(fields)
    return identity,copy.deepcopy(cfg),copy.deepcopy(rules)


def _native_h9_plan(root,context,*,new_execution=False):
    arm=context.get('native_h9_arm','trend_none');fields=_native_h9_arm_fields(arm)
    source=_native_h9_strategy(arm)
    import research_item as Core
    current_runner=S.file_hash(Path(Core.__file__))
    frozen=context.get('manifest',{}).get('native_h9_plan')
    if type(new_execution)is not bool or new_execution and frozen is not None:
        raise ValueError('native_h9_existing_plan_not_new_execution')
    runner_pin=current_runner if new_execution or arm!='trend_none' else NATIVE_H9_HISTORICAL_RUNNER_SHA256
    if frozen is not None:
        ref=frozen.get('budget',{}).get('source_ref',{})
        if (type(ref)is not dict or ref.get('sha256')not in {NATIVE_H9_HISTORICAL_RUNNER_SHA256,current_runner}
                or ref!={'git_path':'core/runner/research_item.py','sha256':ref['sha256'],'folds_count':len(H.folds())}):
            raise ValueError('native_h9_frozen_runner_source_ref')
        runner_pin=ref['sha256']
    identity={'native_profile':NATIVE_H9_PROFILE,'pair':'ETH/USDT:USDT','timeframe':'1h',
        'timerange':H.IS_RANGE,'preheat_hours':240,'folds':H.folds(),'engine':'2026.10',
        'engine_manifest_digest':ENGINE_IMAGE.split('@',1)[1],
        'data_sha256':context['data_sha256'],'execution_config':execution_config(context['config']),
        'strategy_semantic_sha256':H.mechanism_semantic_hash(source),
        'public_market_metadata_sha256':public_input_pin(root),
        'evaluation_sha256':S.digest(context['rules']),
        'history':'UNKNOWN_REVALIDATION_NOT_FIRST_DISCOVERY'}
    identity.update(fields)
    if not identity['public_market_metadata_sha256']:
        raise ValueError('native_h9_frozen_public_metadata_required')
    plan_id=S.digest(identity)
    return {'native_profile':NATIVE_H9_PROFILE,'native_h9_version':context['native_h9_version'],
        'plan_id':plan_id,'continuing_plan_id':plan_id,'identity':identity,
        'binding':_local_binding(context),'strategy_source':source,'strategy_sha256':S.digest(source.encode()),
        'param_id':fields.get('param_id','P1'),'research_purpose':'DEVELOPMENT_ONLY','first_discovery_countable':False,
        'historical_dedup':'UNKNOWN','global_total_trials':'UNKNOWN_NOT_RESET','declared_before_execution':True,
        'budget':{'per_stage':{'wall_seconds':300,'cpu_seconds':400},'max_stages':9,
            'aggregate_wall_seconds':2700,'aggregate_cpu_budget_charge':3600,
            'source_ref':{'git_path':'core/runner/research_item.py','sha256':runner_pin,
                          'folds_count':len(H.folds())}}}


def native_h9_context(root,version):
    """Resolve one immutable H9 input, independent of the current L1 pointer."""
    import history_runtime as History
    require_mode(root);native_policy(root)
    if type(version)is not str or not H.HEX.fullmatch(version):raise ValueError('native_h9_version')
    base='freeze/native_h9_inputs/'+version+'/'
    path=C._safe(root,base+'MANIFEST.json');manifest=S.load(path)
    if type(manifest)is not dict or type(manifest.get('identity'))is not dict:
        raise ValueError('native_h9_manifest_identity')
    arm=manifest['identity'].get('native_h9_arm','trend_none')
    identity,cfg,rules=_native_h9_basis(root,arm)
    if S.digest(identity)!=version:raise ValueError('native_h9_original_basis_changed')
    if (path.stat().st_size>S.MAX_STATE or manifest.get('schema')!='qf.native.h9.frozen-input.v1'
            or manifest.get('identity')!=identity or manifest.get('version')!=version):
        raise ValueError('native_h9_manifest_identity')
    config_path=C._safe(root,base+'config.json');rules_path=C._safe(root,base+'rules.json')
    cfg['datadir']=str(C._safe(root,base+'data'));cfg['exchange']['pair_whitelist']=['ETH/USDT:USDT']
    rules['engine']['version_expected']='2026.10'
    if (config_path.read_bytes()!=S.canonical(cfg)+b'\n'
            or rules_path.read_bytes()!=S.canonical(rules)+b'\n'):
        raise ValueError('native_h9_derived_config_or_rules_changed')
    for name,pin in (('DECLARATION.json',NATIVE_H9_DECLARATION_SHA256),
                     ('INPUT_RECEIPT.json',NATIVE_H9_INPUT_RECEIPT_SHA256)):
        if S.file_hash(C._safe(root,base+name))!=pin:raise ValueError('native_h9_provenance_changed')
    files,binding=History.selected_data(root,'ETH/USDT:USDT',NATIVE_H9_DATA,cfg)
    for name,raw in files.items():
        # The staged original is canonical JSON without a trailing newline;
        # History's validating projection adds one. Preserve the original pin.
        if C._safe(root,base+'data/futures/'+name).read_bytes()+b'\n'!=raw:
            raise ValueError('native_h9_not_exact_closed_projection')
    context={'input_version':version,'native_h9_version':version,'config_path':config_path,
        'config':cfg,'rules':rules,'data_sha256':{n:p['sha256']for n,p in NATIVE_H9_DATA.items()},
        'manifest':manifest,'history_data_binding':binding,
        'frozen_h9_manifest_ref':{'path':base+'MANIFEST.json','sha256':S.file_hash(path)}}
    if arm!='trend_none':context['native_h9_arm']=arm
    plan=_native_h9_plan(root,context)
    if (manifest.get('native_h9_plan')!=plan
            or C._safe(root,base+'strategy.py').read_bytes()!=plan['strategy_source'].encode()):
        raise ValueError('native_h9_frozen_plan_or_strategy_changed')
    context['native_h9_plan']=plan
    return context


def freeze_native_h9(root,stage_relative='state/native_h9_staging/r1',*,arm='trend_none'):
    """Freeze verified inputs only; no active pointer, reservation or execution."""
    import history_runtime as History
    require_mode(root);native_policy(root)
    if stage_relative!='state/native_h9_staging/r1':raise ValueError('native_h9_fixed_staging_path')
    identity,cfg,rules=_native_h9_basis(root,arm);version=S.digest(identity)
    existing=C._safe(root,'freeze/native_h9_inputs/'+version+'/MANIFEST.json')
    if existing.exists():
        context=native_h9_context(root,version);plan=context['native_h9_plan']
        return {'state':'H9_INPUT_FROZEN_INACTIVE','native_h9_version':version,
            'plan_id':plan['plan_id'],'manifest':context['frozen_h9_manifest_ref'],'reserved':False}
    stage=C._safe(root,stage_relative)
    for name,pin in (('DECLARATION.json',NATIVE_H9_DECLARATION_SHA256),
                     ('INPUT_RECEIPT.json',NATIVE_H9_INPUT_RECEIPT_SHA256)):
        if S.file_hash(C._safe(root,stage_relative+'/'+name))!=pin:
            raise ValueError('native_h9_staging_provenance')
    source_cfg=dict(cfg,datadir=str(stage))
    files,binding=History.selected_data(root,'ETH/USDT:USDT',NATIVE_H9_DATA,source_cfg)
    for name,raw in files.items():
        original=C._safe(root,stage_relative+'/futures/'+name).read_bytes()
        if original+b'\n'!=raw:raise ValueError('native_h9_not_exact_closed_projection')
        files[name]=original
    base='freeze/native_h9_inputs/'+version+'/'
    cfg['datadir']=str(C._safe(root,base+'data'));cfg['exchange']['pair_whitelist']=['ETH/USDT:USDT']
    rules['engine']['version_expected']='2026.10'
    context={'input_version':version,'native_h9_version':version,'config_path':C._safe(root,base+'config.json'),
        'config':cfg,'rules':rules,'data_sha256':{n:p['sha256']for n,p in NATIVE_H9_DATA.items()}}
    if arm!='trend_none':context['native_h9_arm']=arm
    payload={base+'data/futures/'+n:raw for n,raw in files.items()}
    payload.update({base+'config.json':S.canonical(cfg)+b'\n',base+'rules.json':S.canonical(rules)+b'\n'})
    # Same immutable writer semantics as existing native freezes: exact files
    # may be recovered; differing bytes are never overwritten.
    for relative,raw in payload.items():
        path=C._safe(root,relative)
        if path.exists()and path.read_bytes()!=raw:raise ValueError('native_h9_unbound_freeze_changed')
    for relative,raw in payload.items():S.exclusive(C._safe(root,relative),raw)
    plan=_native_h9_plan(root,context,new_execution=True)
    payload={base+'strategy.py':plan['strategy_source'].encode(),
        base+'DECLARATION.json':C._safe(root,stage_relative+'/DECLARATION.json').read_bytes(),
        base+'INPUT_RECEIPT.json':C._safe(root,stage_relative+'/INPUT_RECEIPT.json').read_bytes(),
        base+'MANIFEST.json':S.canonical({'schema':'qf.native.h9.frozen-input.v1','version':version,
            'identity':identity,'history_data_binding':binding,'native_h9_plan':plan})+b'\n'}
    for relative,raw in payload.items():S.exclusive(C._safe(root,relative),raw)
    context=native_h9_context(root,version)
    return {'state':'H9_INPUT_FROZEN_INACTIVE','native_h9_version':version,
        'plan_id':plan['plan_id'],'manifest':context['frozen_h9_manifest_ref'],'reserved':False}


def preregister_native_h9(root,version):
    """One explicit H9 TEST arm in the existing pointer/queue; never reattempt."""
    root=Path(root);context=native_h9_context(root,version);plan=context['native_h9_plan']
    with S.lock(root/'state/.core-write.lock'):
        state=S.state_locked(root);historical_base(root,state)
        if state.get('native_test',{}).get('bootstrap')is None:raise ValueError('native_h9_requires_existing_bootstrap')
        matches=[j for j in state['supply']['jobs']if j.get('native_h9_version')==version]
        if matches:
            if len(matches)!=1:raise ValueError('native_h9_duplicate_original_job')
            return {'state':'EXISTING_NATIVE_H9_JOB','item':matches[0]['item'],'reserved':False}
        if any(j['status']in{'RESERVED','STARTING','RESEARCHING','RECONCILE_REQUIRED'}for j in state['supply']['jobs'][96:]):
            raise BlockingIOError('native_h9_original_queue_not_at_boundary')
        relative='freeze/native_plans/'+plan['plan_id']+'.json';path=C._safe(root,relative)
        S.exclusive(path,S.canonical(plan)+b'\n')
        state['native_test']['active_plan']={'plan_id':plan['plan_id'],'manifest':relative,
            'manifest_sha256':S.file_hash(path),'declaration':'EXPLICIT_H9_TEST_BEFORE_EXECUTION;ORIGINAL_QUEUE'}
        S.save_state(root,state)
    return {'state':'H9_NATIVE_PLAN_PREDECLARED','plan_id':plan['plan_id'],'reserved':False}



def preregister_native(root,input_version):
    """One original D24 mechanism on the next independently frozen S6 window."""
    from input_versions import NATIVE_PROFILE
    root = Path(root);bootstrap_native(root)
    context = local_context(root,input_version)
    import input_versions as I
    if I.native_preheat(context['manifest']):
        raise ValueError('native_preheat_BO2_fresh_only')
    if context["manifest"]["identity"].get("native_profile") != NATIVE_PROFILE:
        return {"state": "WAIT_NATIVE_NEW_FROZEN_INPUT", "reserved": False}
    identity = _local_identity(context);plan_id = S.digest(identity)
    with S.lock(root/"state/.core-write.lock"):
        state=S.state_locked(root);book=state["native_test"]
        previous=native_active_plan(root,state)
        if previous is not None and previous["plan_id"] == plan_id:
            return {"state":"EXISTING_NATIVE_PLAN", "plan_id":plan_id, "reserved":False}
        if previous is not None:
            jobs=[j for j in state["supply"]["jobs"]if j.get("local_plan_id")==previous["plan_id"]]
            if len(jobs)!=1 or jobs[0]["status"] not in {"LOCAL_RESULT_READY","FAILED","PACKAGED"}:
                raise BlockingIOError("native_previous_plan_unsettled")
        if any(j.get("local_plan_id")==plan_id for j in state["supply"]["jobs"]):
            raise ValueError("native_reentry_prior_plan_inspect_no_new_attempt")
        source=LOCAL_SOURCE.format(name="QFThinD24"+plan_id[:16])
        value={"plan_id":plan_id,"identity":identity,"binding":_local_binding(context),
            "historical_base":historical_base(root,state),"global_total_trials":"UNKNOWN_NOT_RESET",
            "declared_before_execution":True,"strategy_source":source,"strategy_sha256":S.digest(source.encode()),
            "continuing_plan_id":plan_id,"research_purpose":"DEVELOPMENT_ONLY",
            "first_discovery_countable":False,"historical_dedup":"UNKNOWN"}
        relative="freeze/native_plans/"+plan_id+".json";path=C._safe(root,relative)
        S.exclusive(path,S.canonical(value)+b"\n")
        book["active_plan"]={"plan_id":plan_id,"manifest":relative,"manifest_sha256":S.file_hash(path),
                             "declaration":"FIXED_BEFORE_EXECUTION;STATE_IN_ORIGINAL_JOB"}
        S.save_state(root,state)
        return {"state":"NATIVE_PLAN_PREDECLARED","plan_id":plan_id,"reserved":False}



FRESH_VERSION = "R55-native-frozen-catalogue-v1"
FRESH_SOURCE_PINS = {'freeze/rules.json': {'bytes': 2784, 'sha256': 'a55b65e1bc34f6c142b3e7169d9059a99bb1d6a4aa3e87700cec354f1c85d637'}, 'freeze/freeze_manifest.json': {'bytes': 1910, 'sha256': 'ab33748e66d7d6c025b1e4cfa6633f0cfccd7e2f2aad947a34bfd715c6b754d5'}, 'freeze/batch2.json': {'bytes': 1856, 'sha256': '4bb7f5ae4ee99fb3af3d1242a2f0eb7ddd67b0f36dac369129b13c52c19fbadd'}, 'freeze/batch3.json': {'bytes': 1592, 'sha256': 'c868e772bc04ffc066e4a4644c7381cce0e6c736607689ebe8ffa12bcdd0b3fc'}, 'freeze/batch4.json': {'bytes': 1640, 'sha256': '1e45cf5e456a96ddd2657df30ce594278e8ad5034bbbee474951d1afbde29929'}, 'freeze/batch5.json': {'bytes': 1314, 'sha256': '5e78cee7fb1ad978ea7ba78f109a5ddafa2a9688fd48bc98c7ad5585f52c1258'}, 'freeze/batch6.json': {'bytes': 971, 'sha256': '90b5d592b60ace1d182a7585c1d72fa865ec411e7d7f1a8840ae2ea79611b7fa'}, 'freeze/batch7.json': {'bytes': 910, 'sha256': '63273afabcb2a447cda96072dd23e8b4a79b4ce35bd07ce17f56b75c3bbf59d9'}, 'freeze/batch8.json': {'bytes': 1335, 'sha256': '4c7f96744d80d8d733e0368e3462812a5460d4df51b6ab061a67646d174394b2'}, 'freeze/batch9.json': {'bytes': 1357, 'sha256': '32292604de41a5081d5aefbc2a7aa1442263c5853f3aa196ec1310df11445e8e'}}
FRESH_COORDINATES = [['breakout', 'BO1', 20, 10, '0.02', '-0.035'], ['breakout', 'BO2', 55, 20, '0.02', '-0.04'], ['mean_reversion', 'MR1', 14, 55, '0.015', '-0.03'], ['mean_reversion', 'MR3', 20, 65, '0.012', '-0.028'], ['mean_reversion', 'MR2', 25, 60, '0.015', '-0.025'], ['trend', 'P7', 10, 30, '0.018', '-0.035'], ['trend', 'P2', 12, 48, '0.015', '-0.03'], ['trend', 'P11', 13, 34, '0.016', '-0.032'], ['trend', 'P4', 16, 64, '0.02', '-0.04'], ['trend', 'P8', 20, 80, '0.025', '-0.045'], ['trend', 'P10', 21, 55, '0.018', '-0.035'], ['trend', 'P5', 24, 96, '0.01', '-0.02'], ['trend', 'P9', 34, 89, '0.022', '-0.04'], ['trend', 'P6', 5, 20, '0.012', '-0.025'], ['trend', 'P1', 8, 24, '0.015', '-0.03'], ['trend', 'P3', 8, 24, '0.03', '-0.05']]
FRESH_HISTORY_PINS = {'CAPSULE.json': {'bytes': 900, 'sha256': '05c4a23c6c74f4bc941100262f7ffc34cd974c1a7ff0d7fd1cf3d0a6b4b28f07'}, 'HISTORY_SEED.json': {'bytes': 1668332, 'sha256': '1ab6c255fce4728eae94f8dcb62469f5896d41bd3d326a014967c3f1a73f2020'}, 'ORIGINAL_HISTORY.json': {'bytes': 8034904, 'sha256': '31c8b63d39f6a7695c42c9e4faf26eda91393c70311672bbd59cd1b6c851cbaf'}, 'VERIFICATION_RECEIPT.json': {'bytes': 1165, 'sha256': 'c3da21161a866a4998d24979b5d6bc4f13891879a8d36efefec25703fd980611'}, 'OLD_PUBLIC_KEYS.json': {'bytes': 87, 'sha256': 'af038d2d8256509d179a7b200511828b9b2be2bc92f729135ecd7ef798fdd60e'}}

def _fresh_sources(root):
    sources = {}
    for relative,pin in FRESH_SOURCE_PINS.items():
        path=C._safe(root,relative)
        if not path.is_file() or path.stat().st_size!=pin['bytes'] or S.file_hash(path)!=pin['sha256']:
            raise ValueError('fresh_original_catalogue_source_changed')
        sources[relative]=dict(pin)
    return sources


def _fresh_coordinate(family,row):
    values=[]
    for name in ('minimal_roi','stoploss'):
        value=row.get(name)
        if type(value) not in (str,int,float) or not re.fullmatch(r'-?\d+(?:\.\d+)?',str(value)) or not math.isfinite(float(value)):
            raise ValueError('fresh_coordinate_number')
        values.append(format(float(value),'.12g'))
    if any(type(row.get(k))is not int or not 0<row[k]<1000 for k in ('ema_fast','ema_slow')):
        raise ValueError('fresh_coordinate_integer')
    return [family,row['param_id'],row['ema_fast'],row['ema_slow'],*values]


# The original untyped mark-deviation replay source, for reading settled plans.
_ORIGINAL_MARK_FUNDING_SHA256 = 'd27dfe063041aa226d1296374bb8827126091a39965c1ee7f919f48b9ef56419'


def _fresh_input(context, *, settled_original_funding=False):
    common=_local_identity(context)
    # Input aliases, filesystem paths and engineering releases cannot create a
    # second economic trial. The outer frozen binding still pins the real bytes.
    economic={k:common[k]for k in ('execution_config','timerange','data_sha256','engine','engine_manifest_digest')}
    if common.get('public_market_metadata_sha256'):
        economic['public_market_metadata_sha256']=common['public_market_metadata_sha256']
    if context.get('research_configuration') is not None:
        configuration=context['research_configuration']
        if ('mark_price_deviation' in configuration
                or configuration.get('funding_time_contract')=='EXACT_MS_V1'):
            from producer import research_funding_clock as Funding
            funding_pairs=(configuration['execution_pairs'] if 'mark_price_deviation' in configuration
                           else context['config']['exchange']['pair_whitelist'])
            original=Funding.make_binding(Path(context['config']['datadir']),context['manifest'],
                                          funding_pairs)
            model_sha256=S.file_hash(Path(Funding.__file__).resolve())
            if settled_original_funding:
                if any(p['rate_type_coverage']!='LEGACY_NOT_STOCK_VERIFIED' for p in original['pairs'].values()):
                    raise ValueError('fresh_original_funding_requires_untyped_pages')
                model_sha256=_ORIGINAL_MARK_FUNDING_SHA256
            economic['research_funding']={'method':original['method'],
                'model_sha256':model_sha256,
                'pages':{pair:[{k:page[k] for k in ('bytes','sha256','rows')} for page in selected['pages']]
                         for pair,selected in original['pairs'].items()}}
        return economic, {'costs':context['rules']['costs'],'evaluation':context['rules']['keep_rules'],
            'criteria':configuration['criteria'],'folds':C.research_folds(configuration),
            'budget':{'single_job':True,'stages_per_candidate':2+len(C.research_folds(configuration)),
                      'per_stage_wall_seconds':300,'per_stage_artifacts_bytes':32000000},
            'preheat_hours':configuration['preheat_hours'],'reserved_intervals':configuration['reserved_intervals'],
            'formal_qualification':'NOT_EVALUATED','funding_evidence':'FROZEN_RAW_NOT_ECONOMIC_QUALIFICATION'}
    return economic, {'costs':context['rules']['costs'],'evaluation':context['rules']['keep_rules'],
        'holdout':'NOT_DECLARED','formal_qualification':'NOT_EVALUATED','funding_evidence':'UNKNOWN'}


def _fresh_history(root):
    base=C._safe(root,'freeze/incomplete_history/R282')
    documents={}
    for name,pin in FRESH_HISTORY_PINS.items():
        path=C._safe(root,str((base/name).relative_to(root)))
        if not path.is_file() or path.stat().st_size!=pin['bytes'] or S.file_hash(path)!=pin['sha256']:
            raise ValueError('fresh_history_custody_missing_or_changed')
        if name in ('CAPSULE.json','HISTORY_SEED.json'):
            documents[name]=json.loads(path.read_bytes())
    capsule,seed=documents['CAPSULE.json'],documents['HISTORY_SEED.json']
    if (capsule.get('schema')!='qf.r53.verified-incomplete-hub-history-capsule.v1'
            or capsule.get('scope')!='HUB_RESULT_HISTORY_ONLY'
            or capsule.get('old_total_trial_base')!='UNKNOWN_NOT_RESET'
            or capsule.get('old_failure_base')!='UNKNOWN_NOT_RESET'
            or seed.get('schema')!='qf.r53.incomplete-history-seed.v1'
            or seed.get('source_sha256')!=FRESH_HISTORY_PINS['ORIGINAL_HISTORY.json']['sha256']
            or seed.get('old_total_trial_base')!='UNKNOWN_NOT_RESET'
            or seed.get('old_failure_base')!='UNKNOWN_NOT_RESET'
            or type(seed.get('entries'))is not list
            or len(seed['entries'])!=capsule.get('known_verified_result_documents')):
        raise ValueError('fresh_history_scope')
    index={}
    for row in seed['entries']:
        identity=row.get('identity')
        if (type(identity)is not list or len(identity)!=3
                or any(type(v)is not str or not H.HEX.fullmatch(v)for v in identity)
                or tuple(identity)in index or type(row.get('receipt'))is not str or not row['receipt']):
            raise ValueError('fresh_history_identity')
        index[tuple(identity)]=row
    return index


def _fresh_catalogue(root,context):
    if context.get('research_configuration') is not None:
        return dict(C.research_catalogue(root,context), binding=_local_binding(context))
    sources=_fresh_sources(root)
    specs,_,_=S.catalogue(root)
    unique={}
    for spec in specs:
        coordinate=_fresh_coordinate(spec['family'],spec['row'])
        key=tuple(coordinate)
        unique.setdefault(key,coordinate)
    if sorted(unique)!=sorted(tuple(v)for v in FRESH_COORDINATES):
        raise ValueError('fresh_catalogue_not_original16')
    # Preserve original Core fresh_specs family/question-hash ordering. Each
    # existing batch takes one of each family; no outcome or reward is read.
    def original_key(coordinate):
        family,legacy,fast,slow,roi,stop=coordinate
        row={'param_id':legacy,'ema_fast':fast,'ema_slow':slow,'minimal_roi':roi,'stoploss':stop}
        binding={'strategy_semantic_sha256':S.semantic_hash(S.render(row,'FrozenIdentity')),
            'stage':'IS','timerange':context['manifest']['identity']['timerange'],
            'data_sha256':context['data_sha256'],'costs':context['rules']['costs'],
            'evaluation':context['rules']['keep_rules'],'engine':context['rules']['engine']['version_expected'],
            'family':family}
        return S.digest(binding)
    groups={family:sorted([v for v in unique.values()if v[0]==family],key=original_key)
            for family in ('trend','mean_reversion','breakout')}
    ordered=[]
    while any(groups.values()):
        for family in ('trend','mean_reversion','breakout'):
            if groups[family]:ordered.append(groups[family].pop(0))
    import input_versions as I
    start=I.day(context['manifest']['identity']['timerange'].split('-')[0])
    metadata=[I.validate_data(Path(context['config']['datadir'])/'futures'/name,name,
              context['manifest'])for name in S.DATA_NAMES]
    available=min((int(start.timestamp()*1000)-m['first_utc_ms'])//3600000 for m in metadata)
    members=[]
    for family,legacy,fast,slow,roi,stop in ordered:
        row={'param_id':legacy,'ema_fast':fast,'ema_slow':slow,'minimal_roi':roi,'stoploss':stop}
        source=S.render(row,'FrozenIdentity');tree=ast.parse(source)
        klass=next(n for n in tree.body if isinstance(n,ast.ClassDef))
        assignments={t.id:ast.literal_eval(n.value)for n in klass.body if isinstance(n,ast.Assign)
                     for t in n.targets if isinstance(t,ast.Name)and t.id in ('startup_candle_count','donchian_entry','donchian_exit')}
        needed=max(assignments['startup_candle_count'],assignments.get('donchian_entry',0),assignments.get('donchian_exit',0))
        member={'coordinate':[family,legacy,fast,slow,roi,stop],'row':row,'legacy_param_id':legacy,'family':family,
                'mechanism_semantic_sha256':H.mechanism_semantic_hash(source),
                'startup_candles':assignments['startup_candle_count'],'required_previous_hours':needed,
                'available_preheat_hours':available,'eligible':available>=needed,
                'reason':'L1_DECLARED_STARTUP_ONLY_ANALYSES_UNKNOWN'if available>=needed else'WAIT_FROZEN_PREHEAT',
                'missing_hours':max(0,needed-available)}
        member['member_id']=S.digest(member)
        members.append(member)
    if I.native_preheat(context['manifest']):
        target=context['manifest']['identity']['preheat_completion']
        original=local_context(root,target['source_input_version'])
        original_catalogue=_fresh_catalogue(root,original)
        original_member=_bo2_member(original_catalogue)
        expected=_bo2_preheat_target(root,original,original_catalogue,original_member)
        if target!=expected:raise ValueError('native_preheat_BO2_source_changed')
        members=[m for m in members if m['legacy_param_id']=='BO2']
        if (len(members)!=1 or not members[0]['eligible']
                or members[0]['coordinate']!=original_member['coordinate']):
            raise ValueError('native_preheat_BO2_coordinate_changed')
    economic,evaluation=_fresh_input(context)
    identity={'version':FRESH_VERSION,'economic_input':economic,'evaluation':evaluation,'source_pins':sources,
              'members':members,'order':'ORIGINAL_CORE_FAMILY_QUESTION_HASH_ROUND_ROBIN',
              'budget':{'single_job':True,'max_plan_candidates':1,'max_items_per_batch':1,
                        'existing_plan_upper_bound':12,'existing_batch_upper_bound':3},
              'authority_source_sha256':NATIVE_OWNER_SHA256,'global_total_trials':'UNKNOWN_NOT_RESET',
              'first_discovery_countable':False,'historical_dedup':'UNKNOWN'}
    return {'catalogue_id':S.digest(identity),'identity':identity,'binding':_local_binding(context)}


def _bo2_member(catalogue):
    members=[m for m in catalogue['identity']['members']if m['legacy_param_id']=='BO2']
    if (len(members)!=1 or members[0]['eligible']or members[0]['required_previous_hours']!=55
            or members[0]['startup_candles']!=40
            or members[0]['available_preheat_hours']!=48 or members[0]['missing_hours']!=7):
        raise ValueError('native_preheat_BO2_original_wait_required')
    return members[0]


def _bo2_preheat_target(root,context,catalogue,member):
    import input_versions as I
    state=S.state_locked(root);_fresh_trial_bindings(root,state)
    plan=_fresh_candidate(root,context,catalogue,member,state,_fresh_history(root))
    if plan['history_matches']or any(any(j.get('candidate_hash')==q[0]
            and type(j.get('data_sha256'))is dict and S.digest(j['data_sha256'])==q[1]
            and j.get('evaluation_sha256')==q[2]for q in plan['history_queries'])
            for j in state['supply']['jobs']):
        raise ValueError('native_preheat_BO2_already_tried_or_unresolved')
    return {'purpose':I.BO2_PREHEAT,'only_legacy_param_id':'BO2','required_previous_hours':55,
            'original_startup_candle_count':member['startup_candles'],
            'effective_startup_candle_count':max(member['startup_candles'],member['required_previous_hours']),
            'source_input_version':context['input_version'],'source_catalogue_id':catalogue['catalogue_id'],
            'source_member_id':member['member_id'],'source_candidate_hash':plan['history_queries'][0][0]}


def prepare_bo2_preheat(root,input_version,attempt=1):
    """Declare a missing-warmup repair, without changing the window or queue."""
    import input_versions as I
    root=Path(root);bootstrap_native(root);context=local_context(root,input_version)
    if not I.native_plan(context['manifest'])or I.native_preheat(context['manifest']):
        raise ValueError('native_preheat_original_input_required')
    catalogue=_fresh_catalogue(root,context);member=_bo2_member(catalogue)
    with S.lock(root/'state/.core-write.lock'):
        state=S.state_locked(root)
        if any(j['status']not in {'LOCAL_RESULT_READY','FAILED','PACKAGED'}for j in state['supply']['jobs'][96:]):
            raise BlockingIOError('native_preheat_wait_existing_task_boundary')
        target=_bo2_preheat_target(root,context,catalogue,member)
    return I.make_native_preheat_plan(root,input_version,target,attempt)


_EXPRESSION_B_PACKET_SHA256='66d36077c79cdea13864ba904b5f1a5362d26b531bab190da7aa61b59cacc67b'
_EXPRESSION_B_PIT_SHA256='b89c84f6060c7f1701ca65460190a90c900bee253afeaa297c53cd8f90ae2ac9'


def _expression_isolated_binding(profile, packet_bytes, pit_bytes, source_bytes, config_bytes):
    """Inspect one fixed B research identity; never reserve a native job."""
    import hashlib
    import json
    from decimal import Decimal, InvalidOperation
    from producer import expression_inputs_v1 as Inputs
    from producer import expression_reference_runner_v1 as Reference
    def digest(raw):
        return hashlib.sha256(raw).hexdigest()
    if type(profile) is not dict or type(profile.get('pins')) is not dict:
        raise ValueError('expression_binding_profile')
    body={k:v for k,v in profile.items() if k!='profile_id'}
    try:
        encoded=json.dumps(body,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    except (ValueError,TypeError) as exc:
        raise ValueError('expression_binding_profile') from exc
    pins=profile['pins']
    if (profile.get('profile_id')!=digest(encoded) or profile.get('schema')!='qf.expression-profile-inputs.v1'
            or profile.get('engine')!='2026.11' or profile.get('state')!='PREPARED_UNREGISTERED'
            or profile.get('economic_qualification')!='NOT_GRANTED'):
        raise ValueError('expression_binding_profile')
    if any(type(raw) is not bytes for raw in (packet_bytes,pit_bytes,source_bytes,config_bytes)):
        raise ValueError('expression_binding_bytes')
    if (digest(source_bytes)!=Reference.ORIGINAL_B_SHA256 or pins.get('original_source')!=Reference.ORIGINAL_B_SHA256
            or digest(config_bytes)!=Reference.ORIGINAL_CONFIG_SHA256 or pins.get('execution_config')!=Reference.ORIGINAL_CONFIG_SHA256
            or digest(packet_bytes)!=_EXPRESSION_B_PACKET_SHA256 or pins.get('packet')!=_EXPRESSION_B_PACKET_SHA256
            or digest(pit_bytes)!=_EXPRESSION_B_PIT_SHA256 or pins.get('pit')!=_EXPRESSION_B_PIT_SHA256):
        raise ValueError('expression_binding_original_changed')
    packet=Inputs._json(packet_bytes);config=Inputs._json(config_bytes)
    if type(packet) is not dict or type(config) is not dict:
        raise ValueError('expression_binding_shape')
    try:
        fee=Decimal(str(config['fee'])); original_fee=Decimal(str(packet['source_fee_per_side']))
        if (not fee.is_finite() or not original_fee.is_finite() or original_fee<=0 or fee!=2*original_fee
                or config.get('dry_run') is not True or config.get('timeframe')!='1h'
                or config.get('trading_mode')!='futures'):
            raise ValueError('expression_binding_cost_config')
    except (KeyError,InvalidOperation,TypeError) as exc:
        raise ValueError('expression_binding_cost_config') from exc
    points=packet.get('rebalance_points')
    if type(points) is not list or not points:
        raise ValueError('expression_binding_clock')
    previous=-1
    for point in points:
        if (type(point) is not dict or type(point.get('decision_candle_open_ms')) is not int
                or type(point.get('executable_open_ms')) is not int
                or point['executable_open_ms']!=point['decision_candle_open_ms']+3600000
                or point['executable_open_ms']<=previous or point['executable_open_ms']%3600000
                or type(point.get('long')) is not list or type(point.get('short')) is not list):
            raise ValueError('expression_binding_clock')
        previous=point['executable_open_ms']
    return {'profile_id':profile['profile_id'],'packet_sha256':pins['packet'],'pit_sha256':pins['pit'],
            'source_sha256':pins['original_source'],'config_sha256':pins['execution_config'],
            'points':points,'writer':'NOT_CONNECTED','qualification':'NOT_GRANTED'}


def _expression_isolated_native_config(profile, packet_bytes, pit_bytes, source_bytes, config_bytes):
    """Derive a research-only native base-fee config from the fixed B originals."""
    import copy
    import hashlib
    from producer import expression_inputs_v1 as Inputs
    binding=_expression_isolated_binding(profile,packet_bytes,pit_bytes,source_bytes,config_bytes)
    packet=Inputs._json(packet_bytes); original=Inputs._json(config_bytes)
    history=original.get('qf_panel_history')
    if (original.get('strategy')!='QFHistoricalPanel' or type(history) is not dict
            or type(history.get('frozen_book')) is not dict):
        raise ValueError('expression_native_historical_config_required')
    derived=copy.deepcopy(original)
    derived.pop('strategy');derived.pop('qf_panel_history')
    derived['fee']=packet['source_fee_per_side']
    economic=execution_config(derived)
    canonical=S.canonical(derived)
    return {'config':derived,'economic':economic,'config_sha256':hashlib.sha256(canonical).hexdigest(),
            'original_config_sha256':binding['config_sha256'],'profile_id':binding['profile_id'],
            'changes':['remove_historical_strategy','remove_historical_frozen_book','use_packet_source_fee'],
            'state':'ISOLATED_NOT_REGISTERED','qualification':'NOT_GRANTED'}


def _expression_isolated_renderer(profile, packet_bytes, pit_bytes, source_bytes, config_bytes):
    """Create a node-named research class from fixed B; never queue or execute it."""
    import hashlib
    binding=_expression_isolated_binding(profile,packet_bytes,pit_bytes,source_bytes,config_bytes)
    try:
        original=source_bytes.decode('utf-8')
    except UnicodeDecodeError as exc:
        raise ValueError('expression_render_source_encoding') from exc
    # Candidate-scoped class name is generated, never supplied as code by caller.
    param_id='NR'+S.digest(binding)[:16]
    strategy_class='QFThin'+param_id
    rendered=original+'\n\nclass '+strategy_class+'(QFExpressionPanel):\n    pass\n'
    return {'param_id':param_id,'strategy_class':strategy_class,'source':rendered,
            'source_sha256':hashlib.sha256(rendered.encode()).hexdigest(),
            'binding':binding,'lookahead':'UNKNOWN','recursive':'UNKNOWN',
            'qualification':'NOT_GRANTED','writer':'NOT_CONNECTED'}


def _unsupported_expression_member(member):
    """Known expression capability is not yet supported by the native builder."""
    if type(member) is not dict or type(member.get("row")) is not dict:
        return False
    row = member["row"]
    label = row.get("param_id")
    if type(label) is str and label.casefold().startswith("qfexpressionpanel"):
        return True
    return (member.get("mechanism_profile") == "EXPRESSION_PANEL"
            or "research_expression" in member or "expression" in row)


def _expression_b_prepared_plan(context, catalogue, member):
    """Rebuild a B research identity without registering or authorizing a job."""
    from producer import expression_b_structural_v1 as Structural
    is_f8=context.get('research_configuration', {}).get('research_expression_variant')=='F8_DECISION_ONLY_V1'
    label='QFExpressionPanelF8' if is_f8 else 'QFExpressionPanel'
    if (context.get('research_configuration', {}).get('research_expression_b') is not True
            or member not in catalogue.get('identity', {}).get('members', [])
            or member.get('legacy_param_id') != label):
        raise ValueError('expression_b_prepared_catalogue')
    raw = context.get('expression_originals', {})
    try:
        selected=Structural.fixed_f8(raw['source']) if is_f8 else raw['source']
        structural = Structural.structure(selected) if is_f8 else Structural.fixed_b(selected)
        if (member['mechanism_structural_sha256'] != structural['sha256']
                or member['mechanism_source_sha256'] != S.digest(selected)
                or member['mechanism_semantic_sha256'] != 'UNKNOWN'):
            raise ValueError('expression_b_prepared_identity')
        paired = C.research_pair(context, member['pair'])
        economic, evaluation = _fresh_input(paired)
        rendered = _expression_isolated_renderer(raw['profile'], raw['packet'], raw['pit'], raw['source'], raw['config'])
        if is_f8:
            param='NR'+S.digest({'base_binding':rendered['binding'],'variant_sha256':Structural.F8_SOURCE_SHA256})[:16]
            rendered['strategy_class']='QFThin'+param
            rendered['source']=selected.decode('utf-8')+'\n\nclass '+rendered['strategy_class']+'(QFExpressionPanel):\n    pass\n'
            rendered['source_sha256']=S.digest(rendered['source'].encode())
    except (KeyError, TypeError) as exc:
        raise ValueError('expression_b_prepared_originals') from exc
    identity = {'version': 'qf.expression-b-prepared-plan.v1',
                'catalogue_id': catalogue['catalogue_id'], 'member_id': member['member_id'],
                'structural': structural, 'mechanism_semantic_sha256': 'UNKNOWN',
                'strategy_sha256': rendered['source_sha256'], 'economic': economic, 'evaluation': evaluation}
    return {'plan_id': S.digest(identity), 'identity': identity, 'binding': _local_binding(paired),
            'strategy_source': rendered['source'], 'strategy_class': rendered['strategy_class'],
            'history_status': 'UNKNOWN_NOT_RESET', 'state': 'PREPARED_UNREGISTERED',
            'formal_reports': 'NOT_EXECUTED', 'qualification': 'NOT_GRANTED'}


def _fresh_expression_b_candidate(root, context, catalogue, member, state, index):
    prepared = _expression_b_prepared_plan(context, catalogue, member)
    economic = prepared['identity']['economic']; evaluation = prepared['identity']['evaluation']
    is_f8=context['research_configuration'].get('research_expression_variant')=='F8_DECISION_ONLY_V1'
    identity = {'version': C.NODE_RESEARCH_VERSION, 'profile': 'FIXED_EXPRESSION_F8' if is_f8 else 'FIXED_EXPRESSION_B',
        'mechanism_semantic_sha256': 'UNKNOWN', 'mechanism_structural': prepared['identity']['structural'],
        'original_source_sha256': member['mechanism_source_sha256'], 'pair': member['pair'],
        'execution_config': economic['execution_config'], 'timerange': economic['timerange'],
        'data_sha256': economic['data_sha256'], 'engine': economic['engine'],
        'engine_manifest_digest': economic['engine_manifest_digest'], 'rule': evaluation}
    if is_f8:
        identity['original_source_sha256']=S.digest(context['expression_originals']['source'])
        identity['variant_source_sha256']=member['mechanism_source_sha256']
    for key in ('public_market_metadata_sha256', 'research_funding'):
        if key in economic: identity[key] = economic[key]
    plan_id = S.digest(identity); source = prepared['strategy_source']; binding = prepared['binding']
    param = prepared['strategy_class'].removeprefix('QFThin')
    if not re.fullmatch(r'NR[0-9a-f]{16}', param): raise ValueError('expression_b_prepared_param')
    source_sha = S.digest(source.encode())
    candidate_hash = S.digest({'local_plan_id':plan_id,'input_binding':binding,'strategy_sha256':source_sha,
                               'timerange':identity['timerange'],'stage':'LOCAL_DEV_L1'})
    # Unknown old semantics are not represented as a fabricated legacy query.
    queries = [[candidate_hash, S.digest(identity['data_sha256']), binding['evaluation_sha256']]]
    matches = [index[tuple(q)] for q in queries if tuple(q) in index]
    relative = 'freeze/native_catalogues/'+catalogue['catalogue_id']+'.json'
    question=dict(economic,pair=member['pair'],mechanism_structural=prepared['identity']['structural'],
                  original_source_sha256=identity['original_source_sha256'])
    if is_f8:question['variant_source_sha256']=identity['variant_source_sha256']
    return {'plan_id':plan_id,'identity':identity,'binding':binding,
        'catalogue_ref':{'path':relative,'sha256':S.digest(S.canonical(catalogue)+b'\n'),
                         'catalogue_id':catalogue['catalogue_id']},
        'member_id':member['member_id'],'param_id':param,'historical_base':historical_base(root,state),
        'global_total_trials':'UNKNOWN_NOT_RESET','declared_before_execution':True,'strategy_source':source,
        'strategy_sha256':source_sha,'continuing_plan_id':plan_id,'research_purpose':'DEVELOPMENT_ONLY',
        'first_discovery_countable':False,'historical_dedup':'RETEST' if matches else 'UNKNOWN',
        'history_queries':queries,'history_matches':matches,'history_seed_sha256':FRESH_HISTORY_PINS['HISTORY_SEED.json']['sha256'],
        'independent_supply_not_feedback_application':True,
        'research_configuration':context['manifest']['identity']['research_configuration'],
        'execution_pairs':context['research_configuration']['pairs'],
        'research_question_sha256':S.digest(question)}


def _fresh_expression_generic_candidate(root,context,catalogue,member,state,index):
    if member not in catalogue.get('identity',{}).get('members',[]) or member.get('research_expression_generic') is not True:
        raise ValueError('expression_generic_catalogue')
    paired=C.research_pair(context,member['pair']);proof=paired['expression_research_binding']
    wrapped=C.generic_expression_native_source(proof)
    if (member['legacy_param_id']!=wrapped['param_id'] or member['mechanism_source_sha256']!=wrapped['source_sha256']
            or member['original_source_sha256']!=wrapped['original_source_sha256']):
        raise ValueError('expression_generic_source_changed')
    economic,evaluation=_fresh_input(paired);binding=_local_binding(paired)
    identity={'version':C.NODE_RESEARCH_VERSION,'profile':'ORIGINAL_GENERIC_EXPRESSION',
        'mechanism_semantic_sha256':'UNKNOWN','original_source_sha256':wrapped['original_source_sha256'],
        'strategy_sha256':wrapped['source_sha256'],'original_request_id':proof['identity']['request_id'],
        'pair':member['pair'],'execution_config':economic['execution_config'],'timerange':economic['timerange'],
        'data_sha256':economic['data_sha256'],'engine':economic['engine'],
        'engine_manifest_digest':economic['engine_manifest_digest'],'rule':evaluation}
    for key in ('public_market_metadata_sha256','research_funding'):
        if key in economic:identity[key]=economic[key]
    plan_id=S.digest(identity)
    candidate_hash=S.digest({'local_plan_id':plan_id,'input_binding':binding,'strategy_sha256':wrapped['source_sha256'],
        'timerange':identity['timerange'],'stage':'LOCAL_DEV_L1'})
    queries=[[candidate_hash,S.digest(identity['data_sha256']),binding['evaluation_sha256']]]
    matches=[index[tuple(q)] for q in queries if tuple(q) in index]
    return {'plan_id':plan_id,'identity':identity,'binding':binding,
        'catalogue_ref':{'path':'freeze/native_catalogues/'+catalogue['catalogue_id']+'.json',
            'sha256':S.digest(S.canonical(catalogue)+b'\n'),'catalogue_id':catalogue['catalogue_id']},
        'member_id':member['member_id'],'param_id':wrapped['param_id'],'historical_base':historical_base(root,state),
        'global_total_trials':'UNKNOWN_NOT_RESET','declared_before_execution':True,'strategy_source':wrapped['source'],
        'strategy_sha256':wrapped['source_sha256'],'continuing_plan_id':plan_id,'research_purpose':'DEVELOPMENT_ONLY',
        'first_discovery_countable':False,'historical_dedup':'RETEST' if matches else 'UNKNOWN',
        'history_queries':queries,'history_matches':matches,'history_seed_sha256':FRESH_HISTORY_PINS['HISTORY_SEED.json']['sha256'],
        'independent_supply_not_feedback_application':True,
        'research_configuration':context['manifest']['identity']['research_configuration'],
        'execution_pairs':context['research_configuration']['pairs'],
        'research_question_sha256':S.digest({'economic':economic,'original_request_id':proof['identity']['request_id'],
            'original_source_sha256':wrapped['original_source_sha256']})}


def _fresh_candidate(root,context,catalogue,member,state,index,*,settled_original_funding=False):
    if context.get('research_configuration',{}).get('research_expression_generic') is not None:
        if settled_original_funding:raise ValueError('expression_generic_original_funding_not_supported')
        return _fresh_expression_generic_candidate(root,context,catalogue,member,state,index)
    if (context.get('research_configuration',{}).get('research_expression_b') is True
            and member.get('legacy_param_id') == ('QFExpressionPanelF8' if context['research_configuration'].get('research_expression_variant')=='F8_DECISION_ONLY_V1' else 'QFExpressionPanel')):
        if settled_original_funding: raise ValueError('expression_b_original_funding_not_supported')
        return _fresh_expression_b_candidate(root, context, catalogue, member, state, index)
    if _unsupported_expression_member(member):
        raise ValueError("native_expression_profile_not_declared")
    if ("legacy_param_id" in member and type(member.get("row")) is dict
            and member["row"].get("param_id") != member["legacy_param_id"]):
        raise ValueError("native_catalogue_source_identity_mismatch")
    configured=context.get('research_configuration') is not None
    if configured:context=C.research_pair(context,member['pair'],panel=member.get('research_panel',False),
                                        panel_kind=member.get('research_panel_kind','futures'))
    economic,evaluation=_fresh_input(context,settled_original_funding=settled_original_funding)
    identity={'version':FRESH_VERSION,'catalogue_id':catalogue['catalogue_id'],'member_id':member['member_id'],
              'mechanism_semantic_sha256':member['mechanism_semantic_sha256'],'execution_config':economic['execution_config'],
              'timerange':economic['timerange'],'data_sha256':economic['data_sha256'],'engine':economic['engine'],
              'engine_manifest_digest':economic['engine_manifest_digest'],'rule':evaluation}
    if context.get('public_market_metadata_sha256'):identity['public_market_metadata_sha256']=context['public_market_metadata_sha256']
    if 'research_funding' in economic:identity['research_funding']=economic['research_funding']
    if configured:
        identity.update(version=C.NODE_RESEARCH_VERSION,pair=member['pair'])
        if 'execution_pairs' in member:identity['execution_pairs']=member['execution_pairs']
        identity.pop('catalogue_id');identity.pop('member_id')
    plan_id=S.digest(identity);param=('NR'if configured else'N16')+plan_id[:16]
    source=(C.research_strategy(member['row'],param,context['research_configuration'])
            if configured else S.render(member['row'],param))
    source_sha=S.digest(source.encode());binding=_local_binding(context)
    candidate_hash=S.digest({'local_plan_id':plan_id,'input_binding':binding,'strategy_sha256':source_sha,
                            'timerange':identity['timerange'],'stage':'LOCAL_DEV_L1'})
    # Query Core and native identities; aliases cannot conceal a prior trial.
    legacy_source=(C.research_strategy(member['row'],'FrozenIdentity',context['research_configuration'])
                   if configured and (member['row']['param_id'].startswith(('BOCR','CSM'))
                                      or 'liquidity_wick' in context['research_configuration']
                                      or 'range_compression' in context['research_configuration']
                                      or 'utc_hour_seasonality' in context['research_configuration']
                                      or 'mark_price_deviation' in context['research_configuration'])
                   else S.render(member['row'],'FrozenIdentity'))
    legacy={'strategy_semantic_sha256':S.semantic_hash(legacy_source),
            'stage':'IS','timerange':identity['timerange'],'data_sha256':identity['data_sha256'],
            'costs':context['rules']['costs'],'evaluation':context['rules']['keep_rules'],
            'engine':context['rules']['engine']['version_expected'],'family':member['family']}
    queries=[[candidate_hash,S.digest(identity['data_sha256']),binding['evaluation_sha256']],
             [S.digest(legacy),S.digest(identity['data_sha256']),binding['evaluation_sha256']]]
    matches=[index[tuple(q)]for q in queries if tuple(q)in index]
    relative='freeze/native_catalogues/'+catalogue['catalogue_id']+'.json'
    plan={'plan_id':plan_id,'identity':identity,'binding':binding,'catalogue_ref':{'path':relative,
                'sha256':S.digest(S.canonical(catalogue)+b'\n'),'catalogue_id':catalogue['catalogue_id']},
          'member_id':member['member_id'],'param_id':param,'historical_base':historical_base(root,state),
          'global_total_trials':'UNKNOWN_NOT_RESET','declared_before_execution':True,'strategy_source':source,
          'strategy_sha256':source_sha,'continuing_plan_id':plan_id,'research_purpose':'DEVELOPMENT_ONLY',
          'first_discovery_countable':False,'historical_dedup':'RETEST'if matches else'UNKNOWN',
          'history_queries':queries,'history_matches':matches,'history_seed_sha256':FRESH_HISTORY_PINS['HISTORY_SEED.json']['sha256'],
          'independent_supply_not_feedback_application':True}
    if configured:
        plan['research_configuration']=context['manifest']['identity']['research_configuration']
        if 'execution_pairs' in member:plan['execution_pairs']=member['execution_pairs']
        plan['research_question_sha256']=S.digest(dict(economic, pair=member['pair'],
            mechanism_semantic_sha256=member['mechanism_semantic_sha256']))
        if member.get('research_panel'):plan['research_panel']=True
        if 'research_panel_kind' in member:plan['research_panel_kind']=member['research_panel_kind']
    return plan


def _read_fresh_plan(root,state,pointer,plan,context):
    expected_catalogue=_fresh_catalogue(root,context)
    reference=plan.get('catalogue_ref',{})
    if (reference.get('path')!='freeze/native_catalogues/'+expected_catalogue['catalogue_id']+'.json'
            or reference.get('catalogue_id')!=expected_catalogue['catalogue_id']):
        raise ValueError('fresh_catalogue_reference')
    path=C._safe(root,reference['path'])
    if S.file_hash(path)!=reference.get('sha256') or S.load(path)!=expected_catalogue:
        raise ValueError('fresh_catalogue_original_changed')
    members=[m for m in expected_catalogue['identity']['members']if m['member_id']==plan.get('member_id')]
    if len(members)!=1 or members[0]['eligible']is not True:raise ValueError('fresh_member_not_eligible')
    history=_fresh_history(root)
    expected=_fresh_candidate(root,context,expected_catalogue,members[0],state,history)
    if (expected['plan_id']!=pointer['plan_id']
            and plan['identity'].get('research_funding',{}).get('model_sha256')==_ORIGINAL_MARK_FUNDING_SHA256):
        # Resolve the immutable result before reconstructing the old identity.
        # An unstarted or in-flight plan must use its original running release.
        settled=C.research_followup(root,state,pointer['plan_id'])
        if not settled['parent_result_sha256']:
            raise ValueError('fresh_original_funding_result_required')
        expected=_fresh_candidate(root,context,expected_catalogue,members[0],state,history,
                                  settled_original_funding=True)
    if 'parent_feedback'in plan:
        from consume_feedback import validate_native_parent
        parent=validate_native_parent(root,plan['parent_feedback'],members[0]['family'],members[0].get('pair'))
        expected.update(parent_feedback=parent,independent_supply_not_feedback_application=False)
    if 'research_decision'in plan:
        C.validate_research_followup(root,state,plan['research_decision']);expected['research_decision']=plan['research_decision']
    if (plan!=expected or pointer['plan_id']!=expected['plan_id']or plan['historical_dedup']!='UNKNOWN'):
        raise ValueError('fresh_frozen_plan_changed_or_retest')
    return plan



def _fresh_trial_bindings(root,state):
    # A valid old prefix cannot excuse later jobs lost from a partial restore.
    jobs={j['item']:j for j in state['supply']['jobs']}
    path=C._safe(root,'records/qfthin_research.jsonl')
    if not path.is_file():
        raise ValueError('fresh_trial_ledger_inspect_required')
    with path.open(encoding='utf-8')as stream:
        for line in stream:
            row=json.loads(line)
            if type(row)is not dict:raise ValueError('fresh_trial_record_inspect_required')
            if row.get('classification')!='RESEARCH_ITEM':continue
            job=jobs.get(row.get('item'))
            if job is None or any(k in row and row[k]!=job.get(k)for k in ('attempt_id','candidate_hash')):
                raise ValueError('fresh_trial_job_binding_lost_inspect')


def _native_parent_keys(jobs, previous=None):
    """Preserve the legacy parent namespace."""
    used=set()
    for job in (*jobs, previous or {}):
        value=job.get('parent_feedback')
        if type(value)is not dict or 'feedback_key'not in value:continue
        key=value['feedback_key']
        if type(key)is not str or re.fullmatch('signed-cursor-[0-9a-f]{64}',key)is None:
            raise ValueError('native_signed_parent_identity_inspect')
        used.add(key)
    return used


def preregister_fresh(root,input_version):
    """Select one untried frozen plan, optionally bound to a durable decision."""
    from input_versions import native_plan
    root=Path(root);bootstrap_native(root);context=local_context(root,input_version)
    if not native_plan(context['manifest']):
        return {'state':'WAIT_NATIVE_FRESH_INPUT','reserved':False}
    catalogue=_fresh_catalogue(root,context);index=_fresh_history(root)
    relative='freeze/native_catalogues/'+catalogue['catalogue_id']+'.json'
    with S.lock(root/'state/.core-write.lock'):
        state=S.state_locked(root);_fresh_trial_bindings(root,state)
        book=state['native_test'];previous=native_active_plan(root,state)
        later=state['supply']['jobs'][96:]
        if previous is None and later:
            raise ValueError('fresh_active_plan_lost_inspect')
        def settled(j):
            # A recorded isolation (child provably gone) settles as UNKNOWN: its
            # plan id stays in `seen`, so the candidate is never retried.
            return j['status']in {'LOCAL_RESULT_READY','FAILED','PACKAGED'} or S.isolated(state,j)
        if previous is not None and any(j.get('local_plan_id')!=previous['plan_id']
                and not settled(j)for j in later):
            raise BlockingIOError('fresh_unbound_inflight_plan_inspect')
        if previous is not None:
            jobs=[j for j in state['supply']['jobs']if j.get('local_plan_id')==previous['plan_id']]
            if not jobs or any(not settled(j)for j in jobs):
                return {'state':'EXISTING_NATIVE_PLAN','plan_id':previous['plan_id'],'reserved':False}
            if len(jobs)!=1:raise ValueError('fresh_previous_plan_not_unique')
        previous_original_funding=(previous is not None and previous['binding']['input_version']==input_version
            and previous['identity'].get('research_funding',{}).get('model_sha256')==_ORIGINAL_MARK_FUNDING_SHA256)
        target=C._safe(root,relative)
        if target.exists()and S.load(target)!=catalogue:raise ValueError('fresh_input_alias_or_catalogue_conflict')
        S.exclusive(target,S.canonical(catalogue)+b'\n')
        book['fresh_catalogue']={'path':relative,'sha256':S.file_hash(target),'catalogue_id':catalogue['catalogue_id'],
                                 'input_version':input_version,'evaluation_scope':'EXISTING_COORDINATES_NEW_INPUT_DEVELOPMENT_ONLY'}
        waits=[{'legacy_param_id':m['legacy_param_id'],'reason':m['reason'],'missing_hours':m['missing_hours']}
               for m in catalogue['identity']['members']if not m['eligible']];known=[]
        seen={j.get('local_plan_id')for j in state['supply']['jobs']}
        questions={j.get('research_question_sha256') for j in state['supply']['jobs'] if j.get('research_question_sha256')}
        from consume_feedback import native_followup_requests, followup_allowed, feedback_members
        try:
            used=_native_parent_keys(state['supply']['jobs'],previous)
            requests=[];errors=[]
            for request in native_followup_requests(root,errors=errors):
                if request['feedback_key']in used:continue
                try:
                    if followup_allowed(root,request):requests.append(request)
                except (ValueError,KeyError,TypeError,AttributeError)as exc:
                    errors.append({'feedback_key':request['feedback_key'],'reason':str(exc)[:256]})
        except (ValueError,OSError)as exc:
            requests=[];book['feedback_followup_wait']={'reason':str(exc)[:256],'independent_supply_continues':True}
        else:
            if errors:book['feedback_followup_wait']={'reason':'feedback_parent_quarantined',
                'records':errors,'independent_supply_continues':True}
            else:book.pop('feedback_followup_wait',None)
        members=catalogue['identity']['members']
        decision=C.research_followup(root,state,None if previous is None else previous['plan_id'])if context.get('research_configuration',{}).get('schema_version')==2 else None
        if decision is not None:members=C.research_order(members,decision,context['research_configuration'])
        ordered=[(m,r)for r in requests for m in feedback_members(r,members)]
        ordered.extend((m,None)for m in members if not m.get('feedback_only'))
        for member,parent in ordered:
            if not member['eligible']:continue
            if _unsupported_expression_member(member):
                waits.append(dict(legacy_param_id=member.get('legacy_param_id'),missing_hours=0,
                                  reason='WAIT_NATIVE_EXPRESSION_PROFILE_UNSUPPORTED'))
                continue
            plan=_fresh_candidate(root,context,catalogue,member,state,index)
            if plan['plan_id']in seen:continue
            if plan.get('research_question_sha256')in questions:continue
            if previous_original_funding and member['member_id']==previous['member_id']:
                # A reader upgrade alone does not give this exercised input a
                # new trial. Advance the existing profile cursor instead.
                continue
            local_matches=[{k:j.get(k)for k in ('item','candidate_hash','param_id','stage','timerange',
                'result_sha256','status')}for j in state['supply']['jobs']
                if any(j.get('candidate_hash')==q[0] and type(j.get('data_sha256'))is dict
                    and S.digest(j['data_sha256'])==q[1] and j.get('evaluation_sha256')==q[2]
                    for q in plan['history_queries'])]
            from producer.freqai_research import completed_joint_main_trial
            completed=None if plan['history_matches']or local_matches else completed_joint_main_trial(root,plan)
            if completed and completed['state']=='INSPECT':
                waits.append(dict(legacy_param_id=member['legacy_param_id'],missing_hours=0,
                    reason='WAIT_MAIN_JOINT_RESULT_INSPECT',original=completed));continue
            if plan['history_matches']or local_matches or completed:
                ref='records/native-history-retests/'+plan['plan_id']+'.json'
                evidence={'plan_id':plan['plan_id'],'classification':'RETEST',
                    'queries':plan['history_queries'],'original_references':plan['history_matches'],
                    'local_original_jobs':local_matches,
                    'counts_as_executed_research':False,'global_total_trials':'UNKNOWN_NOT_RESET'}
                if completed:evidence['completed_main_experiment']=completed
                S.exclusive(C._safe(root,ref),S.canonical(evidence)+b'\n')
                known.append(ref);continue
            if parent is not None:
                plan.update(parent_feedback=parent,independent_supply_not_feedback_application=False)
            if decision is not None:plan['research_decision']=decision
            plan_relative='freeze/native_plans/'+plan['plan_id']+'.json';path=C._safe(root,plan_relative)
            if path.exists() and S.load(path)!=plan:
                # Do not relabel an independently frozen orphan as a child,
                # or steal another immutable parent's crash-left declaration.
                if parent is not None:continue
                raise ValueError('fresh_existing_declaration_changed')
            S.exclusive(path,S.canonical(plan)+b'\n')
            book['active_plan']={'plan_id':plan['plan_id'],'manifest':plan_relative,'manifest_sha256':S.file_hash(path),
                                 'declaration':'FIXED_CATALOGUE_BEFORE_EXECUTION;STATE_IN_ORIGINAL_JOB'}
            book['fresh_waits']=waits;S.save_state(root,state)
            return {'state':'FRESH_NATIVE_PLAN_PREDECLARED','plan_id':plan['plan_id'],'param_id':plan['param_id'],
                    'legacy_param_id':member['legacy_param_id'],'reserved':False,'catalogue_id':catalogue['catalogue_id'],
                    'waiting':waits}
        book['fresh_waits']=waits;book['fresh_known_retests']=known;S.save_state(root,state)
        return {'state':'WAIT_NATIVE_FRESH_EXHAUSTED','reserved':False,'catalogue_id':catalogue['catalogue_id'],
                'waiting':waits,'known_retests':len(known),'global_factory_exhausted':False}

def local_replenish(root):
    """A never emits a job into the legacy executable queue.

    RESERVED would be claimed by legacy Loop; LOCAL_RESERVED is incompatible
    with existing C/L0/slot readers. Execution B must close its real interface
    before any allocation/emission. No alternate queue or false terminal state.
    """
    raise ValueError("local_execution_interface_not_reviewed_no_emission")


# B1 is an execution contract for the original runner, not a job writer. B2
# must supply its durable original-loop reservation; A still cannot emit one.
ENGINE_IMAGE = "freqtradeorg/freqtrade@sha256:1bb9a6b11a4dae39444331aa324b139dcd635f6a1c586ce9ecccac17994edc0c"
EXECUTION_MODULES = {"producer/runtime_context_v1.py":"producer.runtime_context_v1","producer/__init__.py":"producer",
    "producer/supply_core.py":"supply_core", "producer/continuing_plan.py":"continuing_plan",
    "producer/historical_research_v1.py":"historical_research_v1",
    "producer/input_versions.py":"input_versions", "producer/throughput.py":"throughput",
    "producer/semantic_ast_v1.py":"semantic_ast_v1", "producer/closed_jobs_v1.py":"producer.closed_jobs_v1",
    "producer/public_market_proxy_v1.py":"public_market_proxy_v1",
    "producer/research_funding_clock.py":"producer.research_funding_clock",
    "producer/funding_source_lineage_v1.py":"producer.funding_source_lineage_v1",
    "producer/expression_inputs_v1.py":"producer.expression_inputs_v1",
    "producer/expression_snapshot_v1.py":"producer.expression_snapshot_v1",
    "producer/expression_reference_runner_v1.py":"producer.expression_reference_runner_v1",
    "producer/expression_b_structural_v1.py":"producer.expression_b_structural_v1",
    "producer/expression_f8_recursive_child_v1.py":"producer.expression_f8_recursive_child_v1",
    "producer/expression_f8_analysis_child_v1.py":"producer.expression_f8_analysis_child_v1",
    "producer/expression_generic_analysis_child_v1.py":"producer.expression_generic_analysis_child_v1",
    "producer/expression_generic_activity_v1.py":"producer.expression_generic_activity_v1",
    "producer/backtest_observation.py":"producer.backtest_observation",
    "producer/expression_renderer_research_v1.py":"producer.expression_renderer_research_v1",
    "producer/expression_dynamic_research_v1.py":"producer.expression_dynamic_research_v1",
    "producer/expression_input_research_v1.py":"producer.expression_input_research_v1",
    "producer/expression_preheat_research_v1.py":"producer.expression_preheat_research_v1",
    "producer/expression_pit_lineage_v1.py":"producer.expression_pit_lineage_v1",
    "producer/pit_history.py":"producer.pit_history",
    "producer/research_allocation.py":"research_allocation",
    "core/producer/development_funnel.py":"core.producer.development_funnel",
    "tools/run_research_block.py":"run_research_block","tools/alpha_factory.py":"alpha_factory",
    "tools/research_batch.py":"research_batch","tools/panel_from_pit.py":"panel_from_pit",
    "tools/vec_panel_screen.py":"vec_panel_screen",
    "producer/expression_f8_recursive_proof_v1.py":"producer.expression_f8_recursive_proof_v1",
    "producer/fine_analysis_plan_v4_research.py":"producer.fine_analysis_plan_v4_research",
    "producer/expression_startup_identity_research_v1.py":"producer.expression_startup_identity_research_v1",
    "producer/expression_closed_comparison_research_v1.py":"producer.expression_closed_comparison_research_v1",
    "producer/fine_analysis_plan_v1.py":"producer.fine_analysis_plan_v1",
    "producer/fine_analysis_bridge.py":"producer.fine_analysis_bridge",
    "producer/freqai_research.py":"producer.freqai_research",
    "producer/freqai_historical_run.py":"producer.freqai_historical_run",
    "producer/loop.py":"loop"}


def loaded_execution(root, runner, *, native_h9=False, plan_view=None, analysis_job=None,
                     v4_research_preflight=False, forward_research_preflight=False):
    """Bind loaded code to Host pins; this neither proves host nor permits adoption."""
    import importlib
    import builtins
    import contextlib
    import hashlib
    import stat
    import sys
    import sysconfig
    import types
    if (type(v4_research_preflight) is not bool or type(forward_research_preflight) is not bool
            or (v4_research_preflight and forward_research_preflight)
            or ((v4_research_preflight or forward_research_preflight)
                and (analysis_job is not None or plan_view is not None or native_h9))):
        raise ValueError("v4_preflight_scope")
    if type(native_h9)is not bool or native_h9 and not native_mode():
        raise ValueError('native_h9_loaded_closure_scope')
    # Verify the objects actually used by this caller, not fresh aliases loaded
    # from the same file. In particular this adapter has one canonical name.
    self_module = sys.modules.get(__name__)
    if (__name__ != "producer.runtime_context_v1" or self_module is None
            or self_module.__dict__ is not globals()
            or getattr(sys.modules.get("producer"),"runtime_context_v1",None) is not self_module
            or os.environ.get("QF_LOCAL_RESEARCH_ONLY") != "1"
            or os.environ.get("QF_RESEARCH_CONCURRENCY","1") != "1"):
        raise ValueError("local_actual_adapter_or_mode")
    import input_versions as I
    import throughput as T
    import semantic_ast_v1 as Semantic
    import public_market_proxy_v1 as Public
    if C.S is not S or C.H is not H or I.S is not S or T.S is not S:
        raise ValueError("local_module_identity_relationship")
    def read_once(path,limit):
        fd = os.open(path,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_NONBLOCK",0))
        try:
            before = os.fstat(fd)
            if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= limit:raise ValueError("local_source_read_bound")
            raw = bytearray()
            while len(raw) <= limit:
                chunk = os.read(fd,min(65536,limit+1-len(raw)))
                if not chunk:break
                raw.extend(chunk)
            after = os.fstat(fd);current = path.lstat()
            if (len(raw) != before.st_size or (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)
                    != (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns)
                    or (current.st_dev,current.st_ino) != (before.st_dev,before.st_ino)):
                raise ValueError("local_source_changed_during_read")
            return bytes(raw),before.st_mode
        finally:os.close(fd)
    def same(value,expected):
        if type(value) is not type(expected):return False
        if type(expected) is dict:
            return (len(value)==len(expected) and all(any(type(k) is type(key) and k==key for k in value)
                and same(value[key],item) for key,item in expected.items()))
        if type(expected) in (list,tuple):return len(value)==len(expected) and all(same(a,b)for a,b in zip(value,expected))
        if type(expected) in (set,frozenset):return len(value)==len(expected) and all(any(same(a,b)for b in expected)for a in value)
        return value == expected
    manifest_path = C._safe(root,"NODE_SOURCE_MANIFEST.json")
    manifest_raw,_ = read_once(manifest_path,524288);manifest = json.loads(manifest_raw)
    manifest_sha = hashlib.sha256(manifest_raw).hexdigest()
    image, profile = configured_engine()
    commit,tag = os.environ.get("QF_NATIVE_SOURCE_COMMIT"),os.environ.get("QF_NATIVE_SOURCE_TAG")
    if (not re.fullmatch(r"[0-9a-f]{40}",commit or "")
            or not re.fullmatch(r"(?:r53-mini-|r55-mini-)[a-z0-9][a-z0-9.-]{0,90}" if native_mode()
                                else r"r53-mini-[a-z0-9][a-z0-9.-]{0,90}",tag or "")
            or type(manifest) is not dict or type(manifest.get("files")) is not dict
            or manifest.get("source_commit") != commit or manifest.get("source_tag") != tag
            or manifest_sha != os.environ.get("QF_NODE_SOURCE_MANIFEST_SHA256")
            or os.environ.get("QF_NATIVE_ENGINE_IMAGE") != image
            or profile["version"] == "2026.11"
                and (manifest.get("engine_image") != image or manifest.get("engine_profile") != profile)):
        raise ValueError("local_fixed_host_source_or_engine_pin")
    modules = {"producer/runtime_context_v1.py":self_module,"producer/__init__.py":sys.modules.get("producer"),"producer/supply_core.py":S,
        "producer/continuing_plan.py":C,"producer/historical_research_v1.py":H,"producer/input_versions.py":I,
        "producer/throughput.py":T,"producer/semantic_ast_v1.py":Semantic,"producer/public_market_proxy_v1.py":Public}
    modules["producer/research_funding_clock.py"] = importlib.import_module("producer.research_funding_clock")
    modules["runner/research_item.py"] = runner
    if plan_view is None:
        active = local_pointer(S.state_locked(root)) if native_mode() else None
    else:
        if (not native_mode() or native_h9 or os.environ.get("QF_NATIVE_TEST_OFFLINE_ONCE") != "1"
                or type(plan_view) is not S._job_store().ActivePlanView):
            raise ValueError("local_active_plan_view_scope")
        active = plan_view.read(root, S.VERSION)
    active_plan=S.load(C._safe(root,active.get('manifest','invalid'))) if type(active)is dict else {}
    if analysis_job is not None:
        if native_h9 or plan_view is not None or not native_mode() or type(analysis_job)is not dict:
            raise ValueError('fine_analysis_loaded_scope')
        import loop as AnalysisLoop
        rows=[j for j in S.state_locked(root)['supply']['jobs'] if j.get('candidate_hash')==analysis_job.get('candidate_hash')]
        if len(rows)!=1 or rows[0].get('attempt_id')!=analysis_job.get('attempt_id'):
            raise ValueError('fine_analysis_loaded_job_changed')
        AnalysisLoop._local_job_binding(root,rows[0])
        spec={'experiment_id':analysis_job['analysis_experiment_id'],'input_version':analysis_job['analysis_input_version'],
              'pit_manifest_path':analysis_job['analysis_pit_manifest_path']}
        if 'analysis_plan_schema' in analysis_job:spec['plan_schema']=analysis_job['analysis_plan_schema']
        prepared,_=AnalysisLoop._fine_analysis_fields(root,spec)
        active_plan,_=AnalysisLoop._fine_analysis_native(root,spec,prepared)
        for relative in ('producer/loop.py','producer/fine_analysis_plan_v1.py','producer/fine_analysis_bridge.py',
                         'producer/freqai_research.py','producer/freqai_historical_run.py'):
            if relative not in manifest['files']:raise ValueError('fine_analysis_loaded_module_missing')
            modules[relative]=importlib.import_module(EXECUTION_MODULES[relative])
    analysis_schema = analysis_job.get('analysis_plan_schema') if analysis_job is not None else None
    forward = forward_research_preflight or analysis_schema == 'qf.fine-analysis-plan.v5-forward-research'
    if forward or v4_research_preflight or analysis_schema == 'qf.fine-analysis-plan.v4-research':
        # The normal non-analysis loaded closure is extended before any v4 plan
        # executes. Old/default releases never enter this explicitly scoped mode.
        required_v4 = ('producer/loop.py','producer/fine_analysis_plan_v1.py',
            'producer/fine_analysis_bridge.py','producer/freqai_research.py',
            'producer/freqai_historical_run.py','producer/fine_analysis_plan_v4_research.py',
            'producer/expression_preheat_research_v1.py','producer/expression_startup_identity_research_v1.py',
            'producer/expression_closed_comparison_research_v1.py','tools/alpha_factory.py','tools/vec_panel_screen.py')
        if forward:
            required_v4 += ('producer/expression_dynamic_research_v1.py',
                            'producer/expression_renderer_research_v1.py',
                            'producer/expression_inputs_v1.py')
        for relative in required_v4:
            if relative not in manifest['files']: raise ValueError('v4_preflight_module_missing')
            modules[relative] = importlib.import_module(EXECUTION_MODULES[relative])
        from producer import fine_analysis_plan_v4_research as V4, fine_analysis_plan_v1 as Legacy
        from producer import fine_analysis_bridge as Bridge, freqai_research as Frequency
        from producer import expression_preheat_research_v1 as Preheat
        if V4.Legacy is not Legacy or V4.Preheat is not Preheat or Legacy.Bridge is not Bridge or Bridge.F is not Frequency:
            raise ValueError('v4_preflight_module_relationship')
    research_configuration=active_plan.get('research_configuration')
    if research_configuration is None:
        research_configuration={}
    if type(research_configuration) is not dict or type(research_configuration.get('value',{})) is not dict:
        raise ValueError('local_active_research_configuration')
    research_values=research_configuration.get('value',{})
    parent_helper='producer/funding_source_lineage_v1.py'
    if parent_helper in manifest['files']:
        modules[parent_helper]=importlib.import_module('producer.funding_source_lineage_v1')
    elif research_values.get('funding_archive_index_sha256'):
        raise ValueError('local_funding_parent_module_missing')
    if analysis_job is not None and 'producer/expression_pit_lineage_v1.py' in manifest['files']:
        for relative in ('producer/expression_pit_lineage_v1.py','producer/pit_history.py'):
            if relative not in manifest['files']:raise ValueError('fine_analysis_pit_module_missing')
            modules[relative]=importlib.import_module(EXECUTION_MODULES[relative])
    expression_modules=('producer/expression_inputs_v1.py','producer/expression_snapshot_v1.py','producer/expression_reference_runner_v1.py','producer/expression_b_structural_v1.py')
    if research_values.get('research_expression_variant')=='F8_DECISION_ONLY_V1':
        expression_modules+=('producer/expression_f8_recursive_child_v1.py','producer/expression_f8_recursive_proof_v1.py')
        if analysis_job is not None:expression_modules+=('producer/expression_f8_analysis_child_v1.py',)
    if research_values.get('research_expression_b') is True:
        for relative in expression_modules:
            if relative not in manifest['files']:
                raise ValueError('local_expression_b_module_missing')
            modules[relative]=importlib.import_module(EXECUTION_MODULES[relative])
    generic_research=research_values.get('research_expression_generic')
    if generic_research is not None:
        if type(generic_research) is not dict:
            raise ValueError('local_active_research_configuration')
        generic_modules=('producer/expression_snapshot_v1.py','producer/backtest_observation.py','producer/expression_generic_analysis_child_v1.py',
            'producer/expression_renderer_research_v1.py','producer/expression_input_research_v1.py',
            'producer/expression_preheat_research_v1.py','producer/expression_pit_lineage_v1.py',
            'producer/expression_inputs_v1.py','producer/pit_history.py','producer/research_allocation.py',
            'core/producer/development_funnel.py','tools/run_research_block.py','tools/alpha_factory.py',
            'tools/research_batch.py','tools/panel_from_pit.py','tools/vec_panel_screen.py')
        if generic_research.get('schema')=='qf.expression-research-source.v3':
            generic_modules+=('producer/expression_generic_activity_v1.py','producer/expression_inputs_v1.py')
        for relative in generic_modules:
            if relative not in manifest['files']:raise ValueError('local_expression_generic_module_missing')
            modules[relative]=importlib.import_module(EXECUTION_MODULES[relative])
    h9=native_h9 or active_plan.get('native_profile')==NATIVE_H9_PROFILE
    configured=active_plan.get('identity',{}).get('version')==C.NODE_RESEARCH_VERSION
    extra=[]
    if h9 or configured:
        entries=(('producer/node_runtime_v1.py','node_runtime_v1'),)
        if h9 or configured:entries+=(('producer/analysis_gate_v1.py','analysis_gate_v1'),)
        if h9:entries+=(('producer/history_runtime.py','history_runtime'),)
        for relative,name in entries:
            modules[relative]=importlib.import_module(name)
        main=sys.modules.get('__main__')
        if main is not None and Path(getattr(main,'__file__','')).resolve()==C._safe(root,'producer/node_runtime_v1.py'):
            extra.append(('producer/node_runtime_v1.py',main))
        # The bridge and plan import the package-qualified module, which can
        # coexist with the node's top-level module. Attest both actual objects.
        alias=sys.modules.get('producer.node_runtime_v1')
        if analysis_job is not None and alias is not None and alias is not modules['producer/node_runtime_v1.py']:
            extra.append(('producer/node_runtime_v1.py',alias))
    # Bind each source-declared contextmanager to the standard wrapper and its
    # original function; the body/default checks below still apply after unwrap.
    # Never trust an arbitrary __wrapped__ chain or a per-function allowlist.
    stdpath = Path(contextlib.__file__)
    if stdpath.resolve() != (Path(sysconfig.get_path("stdlib"))/"contextlib.py").resolve():
        raise ValueError("local_contextlib_path")
    stdraw,_ = read_once(stdpath.resolve(),262144)
    stdcode = compile(stdraw,str(stdpath),"exec",dont_inherit=True,optimize=sys.flags.optimize)
    decorator = next(c for c in stdcode.co_consts if isinstance(c,types.CodeType) and c.co_name=="contextmanager")
    wrapper = next(c for c in decorator.co_consts if isinstance(c,types.CodeType) and c.co_name=="helper")
    if (contextlib.contextmanager.__code__ != decorator or contextlib.contextmanager.__code__.co_filename != str(stdpath)
            or contextlib.contextmanager.__globals__ is not contextlib.__dict__):
        raise ValueError("local_contextlib_code")
    pending = list(modules.items())+extra
    for relative,module in pending:
        if not isinstance(module,types.ModuleType) or sys.modules.get(module.__name__) is not module:
            raise ValueError("local_actual_module_object")
        if relative != "runner/research_item.py":
            name = "producer.runtime_context_v1" if relative=="producer/runtime_context_v1.py" else EXECUTION_MODULES.get(relative)
            if relative == "producer/closed_jobs_v1.py":
                if module.__name__ not in {"closed_jobs_v1","producer.closed_jobs_v1"}:raise ValueError("local_store_module_name")
                name = module.__name__  # exact object returned by the original S loader
            if (h9 or configured) and relative in {'producer/node_runtime_v1.py','producer/analysis_gate_v1.py','producer/history_runtime.py'}:
                name={'producer/node_runtime_v1.py':'node_runtime_v1',
                      'producer/analysis_gate_v1.py':'analysis_gate_v1','producer/history_runtime.py':'history_runtime'}[relative]
                if module is sys.modules.get('__main__') and relative=='producer/node_runtime_v1.py':name='__main__'
                if analysis_job is not None and relative=='producer/node_runtime_v1.py' and module is sys.modules.get('producer.node_runtime_v1'):
                    name='producer.node_runtime_v1'
            if importlib.import_module(name) is not module:raise ValueError("local_canonical_module_not_actual")
        path = C._safe(root,relative)
        source,mode = read_once(path,262144)
        pin = manifest["files"].get(relative,{})
        cached = getattr(getattr(module,"__spec__",None),"cached",None)
        if (pin.get("bytes") != len(source) or pin.get("sha256") != hashlib.sha256(source).hexdigest()
                or pin.get("mode") != ("100755" if mode & 0o111 else "100644")
                or cached is not None and Path(cached).exists()
                or Path(module.__file__).resolve() != path.resolve()):
            raise ValueError("local_loaded_module_path_or_bytes")
        compiled = compile(source,str(path.resolve()),"exec",dont_inherit=True,optimize=sys.flags.optimize)
        parsed = ast.parse(source)
        def literal_default(node):
            # Only source literals and the existing literal constant defaults;
            # never trust a mutated live global as the expected default.
            if isinstance(node,ast.Name) and ((relative=='producer/loop.py' and node.id in ('guardrails','run_research'))
                    or (relative=='producer/pit_history.py' and node.id=='read_url')):
                target=module.__dict__.get(node.id)
                expected=next((c for c in compiled.co_consts if isinstance(c,types.CodeType) and c.co_name==node.id),None)
                if (type(target) is not types.FunctionType or target.__globals__ is not module.__dict__
                        or target.__code__!=expected or target.__code__.co_filename!=str(path.resolve())):
                    raise ValueError('local_default_source_unknown')
                return target
            if isinstance(node,ast.Name) and relative=='tools/vec_panel_screen.py' and node.id=='FULL_ROTATION':
                bindings=[n for n in parsed.body if isinstance(n,ast.Assign) and len(n.targets)==1
                    and isinstance(n.targets[0],ast.Tuple) and [getattr(x,'id',None) for x in n.targets[0].elts]==['FULL_ROTATION','TURNOVER']]
                values=[n.value for n in parsed.body if isinstance(n,ast.Assign) and len(n.targets)==1
                    and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='FEE_MODELS']
                if (len(bindings)!=1 or not isinstance(bindings[0].value,ast.Name) or bindings[0].value.id!='FEE_MODELS'
                        or len(values)!=1 or ast.literal_eval(values[0])!=('full_rotation','turnover')
                        or module.__dict__.get('FULL_ROTATION')!='full_rotation'):
                    raise ValueError('local_default_source_unknown')
                return 'full_rotation'
            if (relative in ('tools/alpha_factory.py','tools/research_batch.py') and isinstance(node,ast.Attribute)
                    and isinstance(node.value,ast.Name) and node.value.id=='V' and node.attr=='FULL_ROTATION'):
                target=module.__dict__.get('V')
                if target is not sys.modules.get('vec_panel_screen') or getattr(target,'FULL_ROTATION',None)!='full_rotation':
                    raise ValueError('local_default_source_unknown')
                return 'full_rotation'
            if (relative=='tools/panel_from_pit.py' and isinstance(node,ast.Call)
                    and isinstance(node.func,ast.Name) and node.func.id=='slice' and len(node.args)==1
                    and isinstance(node.args[0],ast.Constant) and node.args[0].value is None and not node.keywords
                    and 'slice' not in module.__dict__):
                return slice(None)
            if isinstance(node,ast.Name) and relative=='producer/loop.py' and node.id=='PY':
                assignments=[n.value for n in parsed.body if isinstance(n,ast.Assign) and len(n.targets)==1
                             and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='PY']
                expected=ast.parse("os.getenv('QF_THIN_PYTHON', sys.executable)",mode='eval').body
                actual=module.__dict__.get('PY')
                if (len(assignments)!=1 or ast.dump(assignments[0],include_attributes=False)!=ast.dump(expected,include_attributes=False)
                        or type(actual) is not str or actual!=os.getenv('QF_THIN_PYTHON',sys.executable)):
                    raise ValueError('local_default_source_unknown')
                return actual
            if isinstance(node,ast.Name):
                matches = [n.value for n in parsed.body if isinstance(n,ast.Assign)
                    and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id==node.id]
                if len(matches)!=1:raise ValueError("local_default_source_unknown")
                node = matches[0]
            if (isinstance(node,ast.BinOp) and isinstance(node.op,ast.Mult)
                    and isinstance(node.left,ast.Constant) and type(node.left.value) is int
                    and isinstance(node.right,ast.Constant) and type(node.right.value) is int):
                return node.left.value*node.right.value
            if (isinstance(node,ast.BinOp) and isinstance(node.op,ast.LShift)
                    and isinstance(node.left,ast.Constant) and type(node.left.value) is int and 0<=node.left.value<=1
                    and isinstance(node.right,ast.Constant) and type(node.right.value) is int and 0<=node.right.value<=63):
                return node.left.value<<node.right.value
            try:return ast.literal_eval(node)
            except (ValueError,TypeError):raise ValueError("local_default_source_unknown")
        def check_body(namespace,nodes,parent,qual=""):
            code = {c.co_name:c for c in parent.co_consts if isinstance(c,types.CodeType)}
            for node in nodes:
                if isinstance(node,(ast.Assign,ast.AnnAssign)):
                    try:literal = ast.literal_eval(node.value)
                    except (ValueError,TypeError):continue
                    targets = node.targets if isinstance(node,ast.Assign) else [node.target]
                    for target in targets:
                        if (relative=="producer/semantic_ast_v1.py" and isinstance(target,ast.Name) and target.id=="FIELDS"):
                            # This one reviewed constant is completed by a
                            # fixed literal operator loop. Do not execute an
                            # initializer or silently skip its final contents.
                            loops = [n for n in nodes if isinstance(n,ast.For)]
                            if len(loops)!=1:raise ValueError("local_literal_initializer_unknown")
                            loop = loops[0];assignment = loop.body[0] if len(loop.body)==1 else None
                            sub = assignment.targets[0] if isinstance(assignment,ast.Assign) and len(assignment.targets)==1 else None
                            if (not isinstance(loop.target,ast.Name) or loop.target.id!="_operator" or loop.orelse
                                    or not isinstance(sub,ast.Subscript) or not isinstance(sub.value,ast.Name) or sub.value.id!="FIELDS"
                                    or not isinstance(sub.slice,ast.Name) or sub.slice.id!="_operator"
                                    or not isinstance(assignment.value,ast.Tuple) or assignment.value.elts):
                                raise ValueError("local_literal_initializer_unknown")
                            operators = ast.literal_eval(loop.iter)
                            if type(operators) is not tuple or any(type(op) is not str for op in operators):
                                raise ValueError("local_literal_initializer_unknown")
                            literal = dict(literal,**{op:() for op in operators})
                        if isinstance(target,ast.Name) and not same(getattr(namespace,target.id,None),literal):
                            raise ValueError("local_loaded_literal_changed")
                value = vars(namespace).get(node.name) if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)) else None
                if isinstance(node,ast.ClassDef):
                    bases = []
                    for base in node.bases:
                        if not isinstance(base,ast.Name):raise ValueError("local_class_base_unknown")
                        bases.append(module.__dict__.get(base.id,vars(builtins).get(base.id)))
                    expected_bases = tuple(bases) or (object,)
                    members = {n.name for n in node.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))}
                    for n in node.body:
                        targets = n.targets if isinstance(n,ast.Assign) else [n.target] if isinstance(n,ast.AnnAssign) else []
                        if any(not isinstance(t,ast.Name) for t in targets):raise ValueError("local_class_member_unknown")
                        members.update(t.id for t in targets)
                    generated = {"__module__","__qualname__","__doc__","__dict__","__weakref__","__firstlineno__","__static_attributes__"}
                    if (type(value) is not type or value.__module__ != module.__name__ or value.__qualname__ != qual+node.name
                            or len(value.__bases__)!=len(expected_bases) or any(a is not b for a,b in zip(value.__bases__,expected_bases))
                            or set(vars(value))-generated != members):
                        raise ValueError("local_loaded_class_changed")
                    check_body(value,node.body,code[node.name],qual+node.name+".")
                elif isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
                    if node.decorator_list:
                        if (len(node.decorator_list)==1 and isinstance(node.decorator_list[0],ast.Name)
                                and node.decorator_list[0].id=='staticmethod'):
                            if (not qual or ('staticmethod' in module.__dict__ and module.__dict__['staticmethod'] is not staticmethod)
                                    or type(value) is not staticmethod or type(value.__func__) is not types.FunctionType
                                    or hasattr(value.__func__,'__wrapped__')):
                                raise ValueError("local_loaded_decorator_changed")
                            value=value.__func__
                        else:
                            if (len(node.decorator_list)!=1 or not isinstance(node.decorator_list[0],ast.Name)
                                    or node.decorator_list[0].id!="contextmanager"
                                    or module.__dict__.get("contextmanager") is not contextlib.contextmanager
                                    or type(value) is not types.FunctionType or value.__code__!=wrapper or value.__code__.co_filename!=str(stdpath)
                                    or value.__globals__ is not contextlib.__dict__ or value.__defaults__ is not None or value.__kwdefaults__ is not None
                                    or len(value.__closure__ or ())!=1 or type(getattr(value,"__wrapped__",None)) is not types.FunctionType
                                    or value.__closure__[0].cell_contents is not value.__wrapped__ or hasattr(value.__wrapped__,"__wrapped__")):
                                raise ValueError("local_loaded_decorator_changed")
                            value = value.__wrapped__
                    defaults = tuple(literal_default(n) for n in node.args.defaults) or None
                    kwdefaults = {a.arg:literal_default(n) for a,n in zip(node.args.kwonlyargs,node.args.kw_defaults) if n is not None} or None
                    actual = value.__code__ if type(value) is types.FunctionType else None
                    if (actual is None or actual.co_filename != str(path.resolve()) or actual != code.get(node.name)
                            or value.__globals__ is not module.__dict__ or not same(value.__defaults__,defaults)
                            or not same(value.__kwdefaults__,kwdefaults)
                            or (actual.co_freevars == ("__class__",) and (not qual or len(value.__closure__ or ())!=1
                                or value.__closure__[0].cell_contents is not namespace))
                            or (actual.co_freevars != ("__class__",) and value.__closure__ is not None)):
                        raise ValueError("local_loaded_function_changed")
        check_body(module,parsed.body,compiled)
        if relative == "producer/supply_core.py":
            # The original loader's body/defaults are verified before its call.
            store = S._job_store();modules["producer/closed_jobs_v1.py"] = store
            pending.append(("producer/closed_jobs_v1.py",store))
    return {"source_commit":commit,"source_tag":tag,"manifest_sha256":manifest_sha,
            "engine_image":image,"loaded_files":{p:manifest["files"][p] for p in modules},
            "contextlib_source_sha256":hashlib.sha256(stdraw).hexdigest(),"pyc_policy":"PINNED_CACHED_FILE_ABSENT_REQUIRED"}


def engine_metadata():
    import importlib.metadata
    import platform
    import sys
    facts = {"system":platform.system(),"machine":platform.machine(),"python":platform.python_version(),
        "freqtrade":importlib.metadata.version("freqtrade"),"numpy":importlib.metadata.version("numpy"),
        "pandas":importlib.metadata.version("pandas"),"psutil":importlib.metadata.version("psutil"),
        "executable":str(Path(sys.executable).resolve())}
    _, profile = configured_engine()
    expected = {key: profile[key] for key in ("python", "numpy", "pandas", "psutil", "executable")}
    expected.update(system="Linux", machine="aarch64", freqtrade=profile["version"])
    if (any(facts[key] != value for key, value in expected.items())
            or profile["version"] == "2026.11" and importlib.metadata.version("ccxt") != profile["ccxt"]):
        raise ValueError("local_actual_engine_metadata")
    return facts


def execution_guard(root):
    """Read-only current VM/container admission; no key, state write or launch."""
    import throughput as T
    return T.guard(root)


def local_job_fields(root):
    """Read-only frozen identity contract; no item/attempt allocation or emit."""
    return _local_fields(root,S.state_locked(root))


def frozen_job_plan(root,state,job):
    """Read a terminal configured result by its original plan, without moving it.

    An isolated unknown job is read by its own plan too: the queue moved on
    past it, and a late receipt of that attempt is still validated against it."""
    late=job.get('status')=='RECONCILE_REQUIRED' and S.isolation_event(state,job) is not None
    if not native_mode() or not late and (job.get('research_pair') is None
                                          or job.get('status')not in('LOCAL_RESULT_READY','FAILED','PACKAGED')):
        return local_plan(root,state)
    plan_id=job.get('local_plan_id','')
    if not H.HEX.fullmatch(str(plan_id)):raise ValueError('research_terminal_plan_identity')
    relative='freeze/native_plans/'+plan_id+'.json';path=C._safe(root,relative)
    view=dict(state,native_test=dict(state['native_test'],active_plan={
        'plan_id':plan_id,'manifest':relative,'manifest_sha256':S.file_hash(path)}))
    return native_active_plan(root,view)


def _local_fields(root,state,*,plan=None):
    if state["supply"].get("pending_batch") is not None:
        raise ValueError("local_legacy_pending_intent_requires_reconciliation")
    plan = local_plan(root,state) if plan is None else plan
    if plan is None:raise ValueError("local_predeclared_plan_required")
    expected = {"local_plan_id":plan["plan_id"],"continuing_plan_id":plan["plan_id"],
        "research_purpose":"DEVELOPMENT_ONLY","first_discovery_countable":False,"historical_dedup":"UNKNOWN",
        "input_version":plan["binding"]["input_version"],"param_id":(plan["param_id"] if plan["identity"].get("version")in(FRESH_VERSION,C.NODE_RESEARCH_VERSION) else "D24"+plan["plan_id"][:16]),
        "stage":"LOCAL_DEV_L1","timerange":plan["identity"]["timerange"],
        "strategy_sha256":plan["strategy_sha256"],"config_sha256":plan["binding"]["config_sha256"],
        "evaluation_sha256":plan["binding"]["evaluation_sha256"],"data_sha256":plan["identity"]["data_sha256"]}
    expected["candidate_hash"] = S.digest({"local_plan_id":plan["plan_id"],"input_binding":plan["binding"],
        "strategy_sha256":plan["strategy_sha256"],"timerange":expected["timerange"],"stage":expected["stage"]})
    if plan['identity'].get('version')==C.NODE_RESEARCH_VERSION:
        expected.update(research_pair=plan['identity']['pair'],research_config_sha256=plan['research_configuration']['sha256'],
            research_question_sha256=plan['research_question_sha256'],
            research_folds=plan['identity']['rule']['folds'],research_criteria=plan['identity']['rule']['criteria'])
        if 'execution_pairs' in plan:expected['execution_pairs']=plan['execution_pairs']
        deviation=plan['research_configuration']['value'].get('mark_price_deviation')
        if deviation is not None:expected['research_funding_contract']=deviation['funding_contract']
        if plan['research_configuration']['value'].get('funding_time_contract')=='EXACT_MS_V1':
            expected['research_funding_contract']='RAW_MS_FUNDING_EXIT_ENTRY_V1'
        if plan.get('research_panel'):
            expected.update(research_panel=True,research_panel_pairs=plan['research_configuration']['value']['pairs'])
        if 'research_panel_kind' in plan:expected['research_panel_kind']=plan['research_panel_kind']
    if 'parent_feedback'in plan:expected['parent_feedback']=plan['parent_feedback']
    if 'research_decision'in plan:expected['research_decision']=plan['research_decision']
    if plan.get('native_profile')==NATIVE_H9_PROFILE:
        expected.update(param_id=plan['param_id'],stage='LOCAL_DEV_H9',native_h9_version=plan['native_h9_version'])
        expected['candidate_hash']=S.digest({'local_plan_id':plan['plan_id'],'input_binding':plan['binding'],
            'strategy_sha256':plan['strategy_sha256'],'timerange':expected['timerange'],'stage':expected['stage']})
    return plan,expected


def runner_context(root, job, runner, *, reservation_only=False):
    """Validate the original runner/reservation; caller holds core-write for reservation_only."""
    import sys
    if (type(job) is not dict or type(reservation_only) is not bool or not Path(root).is_absolute()
            or str(Path(sys.executable).resolve()) != str(Path(os.environ.get("QF_THIN_PYTHON","")).resolve())
            or any(k in job for k in ("cost_context","historical_version","pair_context_id","pair_context_manifest_sha256"))):
        raise ValueError("local_runner_explicit_unsigned_job")
    loaded = loaded_execution(root,runner)
    engine = engine_metadata()
    state = S.state_locked(root)
    plan,expected = _local_fields(root,state)
    # engine_metadata() has verified the installed interpreter against this profile.
    # Bind the frozen job before the Loop publishes STARTING or the worker writes files.
    _, profile = configured_engine()
    if (plan["identity"].get("engine") != profile["version"]
            or profile["version"] != "2026.10"
            and plan["identity"].get("engine_manifest_digest") != profile["manifest_digest"]):
        raise ValueError("local_result_engine_binding")
    rows = state["supply"]["jobs"]
    matches = [row for row in rows if row.get("candidate_hash")==expected["candidate_hash"]]
    if len(matches)!=1:raise ValueError("local_persistent_job_not_unique")
    persisted = matches[0]
    keys = set(expected)|{"item","attempt_id","status"}
    if (any(type(job.get(k)) is not type(persisted.get(k)) or job.get(k)!=persisted.get(k)for k in keys)
            or any(k in persisted for k in ("cost_context","historical_version","pair_context_id","pair_context_manifest_sha256"))):
        raise ValueError("local_persistent_reservation_changed")
    other_items = [row.get("item")for row in rows if row is not persisted]
    if (any(type(item) is not str or not item.isdigit()for item in other_items)
            or not re.fullmatch(r"[1-9][0-9]{0,8}",str(job.get("item","")))
            or int(job["item"]) <= max([int(item)for item in other_items]+[0])):
        raise ValueError("local_item_conflicts_with_history")
    if (any(job.get(k) != v or type(job.get(k)) is not type(v) for k,v in expected.items())
            or not re.fullmatch(r"[1-9][0-9]{0,8}",str(job.get("item","")))
            or not H.HEX.fullmatch(str(job.get("attempt_id","")))
            or job["attempt_id"] != os.environ.get("QF_JOB_ATTEMPT")
            or job.get("status") not in ({"RESERVED"} if reservation_only else {"STARTING","RESEARCHING"})):
        raise ValueError("local_runner_reservation_changed")
    h9=plan.get('native_profile')==NATIVE_H9_PROFILE
    source = C._safe(root,('freeze/native_h9_inputs/'+job['native_h9_version']+'/strategy.py')
        if h9 else "strategies/qfthin_"+job["param_id"].lower()+".py")
    if S.file_hash(source) != plan["strategy_sha256"] or source.read_text() != plan["strategy_source"]:
        raise ValueError("local_runner_strategy_changed")
    context = native_h9_context(root,job['native_h9_version']) if h9 else local_context(root,plan["binding"]["input_version"])
    if job.get('research_pair') is not None:context=C.research_pair(context,job['research_pair'],panel=job.get('research_panel',False),
                                                                 panel_kind=job.get('research_panel_kind','futures'))
    metadata = public_input_pin(root)
    if metadata is None or plan["identity"].get("public_market_metadata_sha256") != metadata:
        raise ValueError("local_frozen_public_metadata_required")
    from public_market_proxy_v1 import FrozenPublicCache
    cache = FrozenPublicCache(os.environ.get("QF_PUBLIC_CACHE_DIR",""),C._safe(root,"freeze/public_egress.json"),
        ledger_sha256=os.environ.get("QF_PUBLIC_CACHE_LEDGER_SHA256"),
        freeze_sha256=os.environ.get("QF_PUBLIC_FREEZE_SHA256"))
    if cache.sha256 != metadata:raise ValueError("local_public_cache_binding")
    guard = execution_guard(root)
    if not guard["ok"]:
        refusal = BlockingIOError("local_resource_admission_wait:"+guard["reason"])
        refusal.guard = guard
        raise refusal
    return {"context":context,"plan":plan,"source":source,"loaded":loaded,"engine":engine,
            "guard":guard,"public_cache":{"sha256":cache.sha256,"bytes":len(cache.raw),
                "freeze_sha256":cache.freeze_sha256,"ledger_sha256":cache.ledger_sha256}}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Explicit local DEV_ONLY pre-outcome registration; no execution")
    parser.add_argument("--root",required=True)
    parser.add_argument("--preregister-local",required=True,metavar="FROZEN_INPUT_VERSION")
    args = parser.parse_args()
    print(json.dumps(preregister_local(args.root,args.preregister_local),sort_keys=True))
