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
NATIVE_OWNER_SHA256 = "710225a91d50aad765ed4163fff1a579c7a252765d1a43194d868de68e86224e"
NATIVE_CA_SHA256 = "a2505b71aac3eaf562e59c25b208ea0df7927f83286ec6257d8852f096803c11"
NATIVE_BASELINE = {"result_sha256": "b9d6164bf791a1a7ea19fec6f863d4ac502c5baa2edbbb78cff70ebf58f51c38",
                   "trial_prefix_sha256": "ba822d138f3c932fe4d3b65c559dc6b8031eea2697cbf6031ba6bec88ac4770f",
                   "trial_prefix_bytes": 653}


def native_mode():
    return os.environ.get("QF_NATIVE_TEST_RESIDENT") == "1"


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
             "engine_manifest_digest": ENGINE_IMAGE.split("@", 1)[1]}
    if (type(value) is not dict or set(value) != set(fixed) | {"source_manifest_sha256"}
            or any(type(value.get(k)) is not type(v) or value[k] != v for k,v in fixed.items())
            or value.get("source_manifest_sha256") != S.file_hash(C._safe(root,"NODE_SOURCE_MANIFEST.json"))
            or value["source_manifest_sha256"] != os.environ.get("QF_NODE_SOURCE_MANIFEST_SHA256")):
        raise ValueError("native_TEST_policy_scope")
    return value


def local_pointer(state):
    if native_mode():
        return state.get("native_test", {}).get("active_plan")
    return state.get("local_development")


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
    if (start-timedelta(days=2) <= I.day(H.OLD_OOS.split("-")[1]) or start >= end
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
                "stoploss","minimal_roi","timeframe","pair","stages","holdout",
                "formal_qualification","funding_evidence")}, "execution_config":execution_config(context["config"]),
        "timerange":context["manifest"]["identity"]["timerange"],
        "data_sha256":context["data_sha256"], "engine":"2026.10",
        "engine_manifest_digest":"sha256:1bb9a6b11a4dae39444331aa324b139dcd635f6a1c586ce9ecccac17994edc0c"}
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
    if (type(source) is not str or len(source.encode()) > 50_000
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
        if not ledger.is_file() or ledger.stat().st_size > 16_000_000:
            raise ValueError("native_trial_prefix_required")
        prefix = ledger.read_bytes()[:NATIVE_BASELINE["trial_prefix_bytes"]]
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
    context = local_context(root,plan["binding"]["input_version"])
    from input_versions import NATIVE_PROFILE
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


def preregister_native(root,input_version):
    """One original D24 mechanism on the next independently frozen S6 window."""
    from input_versions import NATIVE_PROFILE
    root = Path(root);bootstrap_native(root)
    context = local_context(root,input_version)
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
    "producer/public_market_proxy_v1.py":"public_market_proxy_v1"}


def loaded_execution(root, runner):
    """Bind fresh loaded code to the separately pinned Host source manifest.

    The external commit/tag/manifest pins must come from fixed Host adoption.
    These checks alone do not authenticate a host or permit adoption.
    """
    import importlib
    import builtins
    import contextlib
    import hashlib
    import stat
    import sys
    import sysconfig
    import types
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
    commit,tag = os.environ.get("QF_NATIVE_SOURCE_COMMIT"),os.environ.get("QF_NATIVE_SOURCE_TAG")
    if (not re.fullmatch(r"[0-9a-f]{40}",commit or "")
            or not re.fullmatch(r"(?:r53-mini-|r55-mini-)[a-z0-9][a-z0-9.-]{0,90}" if native_mode()
                                else r"r53-mini-[a-z0-9][a-z0-9.-]{0,90}",tag or "")
            or type(manifest) is not dict or type(manifest.get("files")) is not dict
            or manifest.get("source_commit") != commit or manifest.get("source_tag") != tag
            or manifest_sha != os.environ.get("QF_NODE_SOURCE_MANIFEST_SHA256")
            or os.environ.get("QF_NATIVE_ENGINE_IMAGE") != ENGINE_IMAGE):
        raise ValueError("local_fixed_host_source_or_engine_pin")
    modules = {"producer/runtime_context_v1.py":self_module,"producer/__init__.py":sys.modules.get("producer"),"producer/supply_core.py":S,
        "producer/continuing_plan.py":C,"producer/historical_research_v1.py":H,"producer/input_versions.py":I,
        "producer/throughput.py":T,"producer/semantic_ast_v1.py":Semantic,"producer/public_market_proxy_v1.py":Public}
    modules["runner/research_item.py"] = runner
    # Only S.lock is decorated in this fixed closure. Validate contextlib's
    # specific wrapper code and one original-function closure, never unwrap an
    # arbitrary __wrapped__ chain supplied by an in-process replacement.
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
    pending = list(modules.items())
    for relative,module in pending:
        if not isinstance(module,types.ModuleType) or sys.modules.get(module.__name__) is not module:
            raise ValueError("local_actual_module_object")
        if relative != "runner/research_item.py":
            name = "producer.runtime_context_v1" if relative=="producer/runtime_context_v1.py" else EXECUTION_MODULES.get(relative)
            if relative == "producer/closed_jobs_v1.py":
                if module.__name__ not in {"closed_jobs_v1","producer.closed_jobs_v1"}:raise ValueError("local_store_module_name")
                name = module.__name__  # exact object returned by the original S loader
            if importlib.import_module(name) is not module:raise ValueError("local_canonical_module_not_actual")
        path = C._safe(root,relative)
        source,mode = read_once(path,100_000)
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
            if isinstance(node,ast.Name):
                matches = [n.value for n in parsed.body if isinstance(n,ast.Assign)
                    and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id==node.id]
                if len(matches)!=1:raise ValueError("local_default_source_unknown")
                node = matches[0]
            if (isinstance(node,ast.BinOp) and isinstance(node.op,ast.Mult)
                    and isinstance(node.left,ast.Constant) and type(node.left.value) is int
                    and isinstance(node.right,ast.Constant) and type(node.right.value) is int):
                return node.left.value*node.right.value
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
                        if (len(node.decorator_list)!=1 or not isinstance(node.decorator_list[0],ast.Name)
                                or node.decorator_list[0].id!="contextmanager" or relative!="producer/supply_core.py"
                                or node.name!="lock" or S.contextmanager is not contextlib.contextmanager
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
            "engine_image":ENGINE_IMAGE,"loaded_files":{p:manifest["files"][p] for p in modules},
            "contextlib_source_sha256":hashlib.sha256(stdraw).hexdigest(),"pyc_policy":"PINNED_CACHED_FILE_ABSENT_REQUIRED"}


def engine_metadata():
    import importlib.metadata
    import platform
    import sys
    facts = {"system":platform.system(),"machine":platform.machine(),"python":platform.python_version(),
        "freqtrade":importlib.metadata.version("freqtrade"),"numpy":importlib.metadata.version("numpy"),
        "pandas":importlib.metadata.version("pandas"),"psutil":importlib.metadata.version("psutil"),
        "executable":str(Path(sys.executable).resolve())}
    if any(facts[k] != v for k,v in {"system":"Linux","machine":"aarch64","python":"3.14.10",
            "freqtrade":"2026.10","numpy":"2.5.4","pandas":"3.0.6","psutil":"7.2.2"}.items()):
        raise ValueError("local_actual_engine_metadata")
    return facts


def execution_guard(root):
    """Real telemetry, original T decision; unsupported frequency stays UNKNOWN."""
    import psutil
    import throughput as T
    cpu = psutil.cpu_percent(interval=.5)
    memory,disk = psutil.virtual_memory(),psutil.disk_usage(str(root))
    try: frequency = psutil.cpu_freq()
    except (OSError,RuntimeError,NotImplementedError): frequency = None
    sample = {"cpu_pct":cpu,"memory_available_fraction":memory.available/memory.total,
        "disk_free_bytes":disk.free,"disk_total_bytes":disk.total,
        "frequency_mhz":frequency.current if frequency else "UNKNOWN",
        "frequency_max_mhz":frequency.max if frequency and frequency.max > 0 else "UNKNOWN",
        "paging_bytes_per_second":"UNKNOWN","temperature":"UNKNOWN"}
    return T.decide(sample,S.load(Path(root)/"state/continuation.json",{}).get("guardrails",{}),T.requested(root))


def local_job_fields(root):
    """Read-only frozen identity contract; no item/attempt allocation or emit."""
    return _local_fields(root,S.state_locked(root))


def _local_fields(root,state):
    if state["supply"].get("pending_batch") is not None:
        raise ValueError("local_legacy_pending_intent_requires_reconciliation")
    plan = local_plan(root,state)
    if plan is None:raise ValueError("local_predeclared_plan_required")
    expected = {"local_plan_id":plan["plan_id"],"continuing_plan_id":plan["plan_id"],
        "research_purpose":"DEVELOPMENT_ONLY","first_discovery_countable":False,"historical_dedup":"UNKNOWN",
        "input_version":plan["binding"]["input_version"],"param_id":"D24"+plan["plan_id"][:16],
        "stage":"LOCAL_DEV_L1","timerange":plan["identity"]["timerange"],
        "strategy_sha256":plan["strategy_sha256"],"config_sha256":plan["binding"]["config_sha256"],
        "evaluation_sha256":plan["binding"]["evaluation_sha256"],"data_sha256":plan["identity"]["data_sha256"]}
    expected["candidate_hash"] = S.digest({"local_plan_id":plan["plan_id"],"input_binding":plan["binding"],
        "strategy_sha256":plan["strategy_sha256"],"timerange":expected["timerange"],"stage":expected["stage"]})
    return plan,expected


def runner_context(root, job, runner, *, reservation_only=False):
    """Validate a reserved or running job without changing the original queue.

    reservation_only requires the caller to hold the original core-write lock;
    this function does not acquire it or claim to reserve anything. Derive plan,
    expected fields and persistent job from one read-only snapshot. The runner
    default cannot execute RESERVED. Source/telemetry work under the caller's
    lock may take time; B2 must use its sole original writer, not nest locks.
    """
    import sys
    if (type(job) is not dict or type(reservation_only) is not bool or not Path(root).is_absolute()
            or str(Path(sys.executable).resolve()) != str(Path(os.environ.get("QF_THIN_PYTHON","")).resolve())
            or any(k in job for k in ("cost_context","historical_version","pair_context_id","pair_context_manifest_sha256"))):
        raise ValueError("local_runner_explicit_unsigned_job")
    loaded = loaded_execution(root,runner)
    engine = engine_metadata()
    state = S.state_locked(root)
    plan,expected = _local_fields(root,state)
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
    source = C._safe(root,"strategies/qfthin_"+job["param_id"].lower()+".py")
    if S.file_hash(source) != plan["strategy_sha256"] or source.read_text() != plan["strategy_source"]:
        raise ValueError("local_runner_strategy_changed")
    context = local_context(root,plan["binding"]["input_version"])
    metadata = public_input_pin(root)
    if metadata is None or plan["identity"].get("public_market_metadata_sha256") != metadata:
        raise ValueError("local_frozen_public_metadata_required")
    from public_market_proxy_v1 import FrozenPublicCache
    cache = FrozenPublicCache(os.environ.get("QF_PUBLIC_CACHE_DIR",""),C._safe(root,"freeze/public_egress.json"),
        ledger_sha256=os.environ.get("QF_PUBLIC_CACHE_LEDGER_SHA256"),
        freeze_sha256=os.environ.get("QF_PUBLIC_FREEZE_SHA256"))
    if cache.sha256 != metadata:raise ValueError("local_public_cache_binding")
    guard = execution_guard(root)
    if not guard["ok"]:raise BlockingIOError("local_resource_admission_wait:"+guard["reason"])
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
