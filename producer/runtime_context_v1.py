"""Single-worker adapter for the original loop, with unsigned local originals.

No own scheduler, network client, downloader, signer, uploader or order writer.
An explicit pre-outcome preregister_local call must precede any reservation.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import sys
import continuing_plan as C
import supply_core as S
H = C.H

MAX_LOCAL_RESULTS = 4096
MAX_LOCAL_BYTES = 128*1024**2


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


def guard(root):
    import psutil
    import throughput as T
    try:
        cpu = psutil.cpu_percent(interval=.5)
        memory, disk = psutil.virtual_memory(), psutil.disk_usage(str(root))
        sample = {"cpu_pct":cpu,"memory_available_fraction":memory.available/memory.total,
            "disk_free_bytes":disk.free,"disk_total_bytes":disk.total,
            "frequency_mhz":"UNKNOWN","frequency_max_mhz":"UNKNOWN",
            "paging_bytes_per_second":"UNKNOWN","temperature":"UNKNOWN"}
        previous = S.load(Path(root)/"state/continuation.json",{}).get("guardrails",{})
        return T.decide(sample,previous,T.requested(root))
    except (OSError,ValueError,ImportError,AttributeError) as error:
        return {"ok":False,"reason":"RESOURCE_SOURCE_UNKNOWN","error":type(error).__name__}


def local_outbox_usage(root):
    directory = C._safe(root, "local_outbox")
    paths = list(directory.glob("*.json"))
    if any(p.is_symlink() or not p.is_file() for p in paths):
        raise ValueError("local_outbox_file_boundary")
    count, size = len(paths), sum(p.stat().st_size for p in paths)
    return {"results":count, "bytes":size, "max_results":MAX_LOCAL_RESULTS,
            "max_bytes":MAX_LOCAL_BYTES, "at_capacity":count >= MAX_LOCAL_RESULTS or size >= MAX_LOCAL_BYTES}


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


def validate_job(root, job):
    require_mode(root)
    plan = local_plan(root, S.load(Path(root)/"state/continuation.json", {}))
    if plan is None:
        raise ValueError("local_predeclared_plan_required")
    key, identity = plan["plan_id"], plan["identity"]
    param = "D24"+key[:16]
    source = LOCAL_SOURCE.format(name="QFThin"+param).encode()
    expected = local_job_fields(plan)
    if (any(job.get(k) != v for k,v in expected.items())
            or type(job.get("item")) is not str or not re.fullmatch(r"[1-9][0-9]{0,11}",job["item"])
            or job.get("cost_context") or job.get("historical_version") or job.get("history_stage_reservation")):
        raise ValueError("local_job_frozen_identity")
    path = C._safe(root,"strategies/qfthin_"+param.lower()+".py")
    if S.file_hash(path) != S.digest(source):
        raise ValueError("local_strategy_original_changed")
    return plan


def jobs(root):
    require_mode(root)
    with S.lock(Path(root)/"state/.core-write.lock"):
        state = S.state_locked(root)
        if state["supply"].get("pending_batch"):
            raise BlockingIOError("local_foreign_batch_intent")
        all_jobs = [dict(j) for j in state["supply"]["jobs"]]
    current = [j for j in all_jobs if j.get("local_plan_id")]
    if len(current) > 1:
        raise ValueError("local_single_job_boundary")
    for job in all_jobs:
        if job not in current and job.get("status") not in {"LOCAL_RESULT_READY","HISTORY_RETEST","PACKAGED","FAILED"}:
            raise BlockingIOError("local_foreign_or_unknown_work")
    for job in current:
        validate_job(root, job)
        if job.get("status") not in {"RESERVED","STARTING","RESEARCHING","RECONCILE_REQUIRED","RESULT_READY","LOCAL_RESULT_READY","FAILED"}:
            raise ValueError("local_job_status_unknown")
    return current


def admit(root):
    usage = local_outbox_usage(root)
    raw = C._safe(root,"state/continuation.json")
    if usage["at_capacity"] or (raw.exists() and raw.stat().st_size+32768 > S.MAX_STATE):
        S.observe(root, action="WAIT_LOCAL_CAPACITY", local_capacity=usage)
        return False
    return True


def replenish(root):
    require_mode(root)
    return local_replenish(root)


def before_run(root, job):
    validate_job(root,job)
    if job.get("status") != "RESERVED":
        raise ValueError("local_reservation_required")
    directory = C._safe(root,"items/"+job["item"])
    if directory.exists() and any(directory.iterdir()):
        raise BlockingIOError("local_unreceipted_item_no_recompute")


def run(root, job):
    from loop import run_research
    return run_research(root,job,python=sys.executable)


def validate_result(root, job):
    validate_job(root,job)
    directory = C._safe(root,"items/"+job["item"])
    result = S.load(directory/"result.json")
    binding = {"strategy_sha256":job["strategy_sha256"],"data_sha256":job["data_sha256"],
        "config_sha256":job["config_sha256"],"evaluation_sha256":job["evaluation_sha256"],
        "input_version":job["input_version"]}
    metadata = public_input_pin(root)
    if metadata:
        binding["public_market_metadata_sha256"] = metadata
    if (type(result) is not dict or result.get("research_status") != "COMPLETE"
            or result.get("candidate_hash") != job["candidate_hash"] or result.get("attempt_id") != job["attempt_id"]
            or result.get("input_binding") != binding or result.get("timerange") != job["timerange"]
            or result.get("historical_dedup") != "UNKNOWN" or result.get("first_discovery_countable") is not False
            or result.get("trial_counts") != trial_counts(root) or result.get("economic_evidence") != "INSUFFICIENT"):
        raise ValueError("local_result_identity")
    runs = result.get("runs")
    if type(runs) is not list or [r.get("tag") for r in runs] != LOCAL_RULE["stages"]:
        raise ValueError("local_result_four_stages_required")
    for run_result in runs:
        tag = run_result["tag"]
        receipt = S.load(directory/(tag+".execution.json"),{})
        invocation = receipt.get("invocation",{})
        if (receipt.get("status") != "EXITED" or receipt.get("result") != {k:v for k,v in run_result.items() if k != "timerange"}
                or receipt.get("binding") != S.digest(invocation)
                or invocation.get("input_binding") != binding or invocation.get("attempt_id") != job["attempt_id"]
                or run_result.get("attempt_id") != job["attempt_id"] or run_result.get("exit_code") != 0
                or run_result.get("timed_out") or run_result.get("resource_stop") or run_result.get("metrics_error")
                or run_result.get("metrics_evidence",{}).get("source") != "EXACT_FRESH_BACKTEST_ZIP_V1"):
            raise ValueError("local_stage_original_required")
        proof = run_result["metrics_evidence"]
        if (proof.get("input_binding") != binding or proof.get("invocation_binding") != receipt["binding"]
                or run_result.get("invocation_binding") != receipt["binding"]):
            raise ValueError("local_stage_metrics_binding")
        from datetime import timedelta
        import input_versions as I
        left,right = map(I.day,job["timerange"].split("-"))
        middle = left+timedelta(days=max(1,(right-left).days//2))
        intervals = {"main":job["timerange"],"cost2x":job["timerange"],
            "wf1":left.strftime("%Y%m%d")+"-"+middle.strftime("%Y%m%d"),
            "wf2":middle.strftime("%Y%m%d")+"-"+right.strftime("%Y%m%d")}
        context = local_context(root,job["input_version"])
        config = directory/"config_cost2x.json" if tag == "cost2x" else context["config_path"]
        argv = ["-m","freqtrade","backtesting","--config",str(config),"--datadir",context["config"]["datadir"],
            "--userdir",str(Path(root)/"user_data"),"--strategy-path",str(Path(root)/"strategies"),
            "--strategy","QFThin"+job["param_id"],"--timeframe","1h","--timerange",intervals[tag],
            "--export","trades","--cache","none","--backtest-directory",str(directory/"stages"/tag/"artifacts")]
        if invocation.get("argv") != argv or invocation.get("python") != sys.executable or run_result.get("timerange") != intervals[tag]:
            raise ValueError("local_stage_canonical_invocation")
        for stream in ("stdout","stderr"):
            expected = directory/(tag+"."+stream+".txt")
            if (run_result.get(stream+"_path") != str(expected)
                    or expected.is_symlink() or not expected.is_file()
                    or S.file_hash(expected) != run_result.get(stream+"_sha256")):
                raise ValueError("local_stage_log_changed")
        artifacts = run_result.get("artifacts",[])
        if not 1 <= len(artifacts) <= 16 or len([a for a in artifacts if a.get("path","").endswith(".zip")]) != 1:
            raise ValueError("local_stage_unique_artifact")
        expected_dir = directory/"stages"/tag/"artifacts"
        for artifact in artifacts:
            path = Path(artifact["path"])
            C._safe(root,str(path.relative_to(root)))
            if (path.is_symlink() or path.parent != expected_dir or not path.is_file()
                    or path.stat().st_size != artifact.get("bytes") or S.file_hash(path) != artifact.get("sha256")):
                raise ValueError("local_stage_artifact_changed")
    return result


def recover(root,job):
    validate_job(root,job)
    path = C._safe(root,"items/"+job["item"]+"/result.json")
    if path.exists():
        validate_result(root,job)
        return S.update_job(root,job["candidate_hash"],status="RESULT_READY",recovered_at=S.now())
    if job.get("pid") and job.get("born") and S.process_alive(job["pid"],job["born"]) is not False:
        return job
    return S.update_job(root,job["candidate_hash"],status="RECONCILE_REQUIRED",
        reason="local_previous_exit_unknown_no_recompute",observed_at=S.now())


def local_result(root, job):
    result = validate_result(root,job)
    path = Path(root)/"items"/job["item"]/"result.json"
    target = C._safe(root,"local_outbox/"+job["candidate_hash"]+".json")
    value = {"schema_version":1,"kind":"LOCAL_UNSIGNED_RESEARCH_RESULT","producer_id":"research-01",
        "candidate_hash":job["candidate_hash"],"item":job["item"],"attempt_id":job["attempt_id"],
        "result_path":"items/"+job["item"]+"/result.json","result_sha256":S.file_hash(path),
        "input_binding":result["input_binding"],"historical_dedup":"UNKNOWN",
        "first_discovery_countable":False,"formal_qualification":"NOT_EVALUATED","signed":False,"uploaded":False,
        "trial_counts":trial_counts(root)}
    raw = S.canonical(value)+b"\n"
    usage = local_outbox_usage(root)
    if not target.exists() and (usage["results"]+1 > MAX_LOCAL_RESULTS or usage["bytes"]+len(raw) > MAX_LOCAL_BYTES):
        raise BlockingIOError("local_outbox_capacity")
    S.exclusive(target,raw)
    return S.update_job(root,job["candidate_hash"],status="LOCAL_RESULT_READY",
        local_result_ref="local_outbox/"+target.name,result_sha256=value["result_sha256"],
        delivery_kind="LOCAL_UNSIGNED_RESEARCH_RESULT")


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
    if (start < I.day(H.OLD_OOS.split("-")[1]) or start >= end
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
        value = {"plan_id":plan_id, "identity":identity, "binding":_local_binding(context),
                 "historical_base":baseline,"global_total_trials":"UNKNOWN_NOT_RESET","declared_before_execution":True}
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
        S.exclusive(C._safe(root, relative), raw)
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
        source = LOCAL_SOURCE.format(name="QFThin"+param).encode()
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
        "strategy_sha256":S.digest(LOCAL_SOURCE.format(name="QFThin"+param).encode()),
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
