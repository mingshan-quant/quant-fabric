"""Original-writer cost sensitivity adapter, candidate only.

Uses existing Core locks/pending_batch/jobs/item files/result delivery. No new
scheduler, ledger, trading package, authentication scheme or model calibration.
Reserve reads only the existing modern status cache, then validates the whole
Root seal/control binding and fixed local D originals. The legacy free request
entry is closed. Cache checksums are not a new authentication scheme; original
protected HTTPS refresh, fixed Root adoption, current Owner and loop guards
remain required.
"""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from functools import wraps
from pathlib import Path
import base64
import json
import re
import cost_application_proposal_v1 as P
import supply_core as S
import cost_application_preparer_v1 as Prep
import cost_application_target_v1 as T

SourceError=Prep.SourceError

class OriginalSourceUnavailable(SourceError):pass

class FrozenStateError(ValueError):pass

def frozen_state(function):
    """A corrupt durable context is a state fault, never optional source WAIT."""
    @wraps(function)
    def checked(*args,**kwargs):
        try:return function(*args,**kwargs)
        except OriginalSourceUnavailable:raise
        except SourceError as exc:raise FrozenStateError(str(exc)) from exc
    return checked

def original_context(root,job):
    """A changed loaded history module is unavailable evidence, not a rebind."""
    import input_versions as I
    try:return I.resolve(root,job)
    except ValueError as exc:
        if str(exc)=="history_loaded_source_changed":
            raise OriginalSourceUnavailable(str(exc)) from exc
        raise

def source_wait(reason):
    return {"state":"COST_BRANCH_WAIT","reason":str(reason),"source":"UNKNOWN",
        "applied":0,"blocks_original_research":False,"checked_at":S.now(),
        "release_condition":"restore the exact reviewed original history source; do not rebind old inputs"}

REQUEST = "freeze/cost_application_request.json"
LIMIT = 262144
CONTEXT_KEYS = {"context_id","manifest_sha256","relative","reevaluation_id","original_candidate_hash"}

def need(ok, why):
    if not ok:raise SourceError("cost_runtime_"+why)

def _mapping(value,keys,reason):
    need(type(value) is dict and keys <= set(value),reason)
    return value

def _rule_parts(rule,baseline,window):
    """Normalize only malformed INPUT shapes; no I/O or state exceptions caught."""
    _mapping(rule,{"schema_version","kind","LIVE","mode","role","source","target","formula","rule_id","declared_at"},"frozen_rule_shape")
    need(type(rule["rule_id"]) is str and type(rule["declared_at"]) is str,"frozen_rule_header_types")
    source=_mapping(rule["source"],{"window_id","run_id","package_sha256","strategy_class","pair","starts_at","ends_at",
        "policy_sha256","complete_frozen_window_inventory_required","min_closed_references","required_sides","units_required"},"frozen_rule_source_shape")
    target=_mapping(rule["target"],{"item","raw_stage","timerange","pair","engine","config_sha256","result_sha256",
        "strategy_sha256","historical_version","history_protocol","configured_fee_per_leg","development_role","slippage_characterization"},"frozen_rule_target_shape")
    formula=_mapping(rule["formula"],{"adverse_bps","extra_rate","conservative_engine_fee","stress_engine_fee",
        "engine_rate_precision","max_engine_fee_per_leg_including_stress","guard_exceeded"},"frozen_rule_formula_shape")
    _mapping(baseline,{"development_scope","baseline_costs","stage","timerange","pair","engine","config_sha256",
        "original_result_sha256","strategy_sha256"},"frozen_rule_baseline_shape")
    scope=_mapping(baseline["development_scope"],{"source_item","historical_version","history_protocol"},"frozen_rule_development_scope_shape")
    costs=_mapping(baseline["baseline_costs"],{"fee_rate_per_leg"},"frozen_rule_costs_shape")
    _mapping(window,{"body","policy_sha256"},"frozen_rule_window_shape")
    w=_mapping(window["body"],{"window_id","run_id","package_sha256","strategy_class","pair","starts_at","ends_at"},"frozen_rule_window_body_shape")
    need(all(type(source[k]) is str and type(w[k]) is str for k in ("window_id","run_id","package_sha256","strategy_class","pair","starts_at","ends_at"))
         and type(source["policy_sha256"]) is str and type(window["policy_sha256"]) is str
         and type(source["min_closed_references"]) is int and 2<=source["min_closed_references"]<=32
         and type(source["required_sides"]) is list and source["required_sides"]==["buy","sell"]
         and type(source["units_required"]) is dict,"frozen_rule_source_types")
    need(type(target["item"]) is int and 0<target["item"]<=2**53-1
         and type(scope["source_item"]) is str and scope["source_item"].isdigit()
         and all(type(v) is str for v in formula.values())
         and all(type(target[k]) is str for k in ("raw_stage","timerange","pair","engine","config_sha256","result_sha256",
             "strategy_sha256","historical_version","history_protocol","configured_fee_per_leg","development_role","slippage_characterization"))
         and all(type(scope[k]) is str for k in ("historical_version","history_protocol"))
         and type(costs["fee_rate_per_leg"]) is str,"frozen_rule_target_formula_types")
    return source,target,formula,w,scope

def validate_frozen_rule(policy,rule,baseline):
    """Deterministic view of the actual frozen rule; no post-window rule fitting."""
    _mapping(policy,{"source_window","minimum_closed_references","required_sides","max_fee_per_leg","policy_id","frozen_at"},"frozen_policy_shape")
    source,target,formula,w,scope=_rule_parts(rule,baseline,policy["source_window"])
    need(type(rule) is dict and rule.get("schema_version")==1 and type(rule.get("schema_version")) is int
         and rule.get("kind")=="FROZEN_BENCHMARK_DERIVED_FEE_EQUIVALENT_SENSITIVITY_RULE"
         and rule.get("LIVE") is False and rule.get("mode")=="TEST_RESEARCH_ONLY"
         and rule.get("role")=="RESEARCH_RULE_NOT_RESOURCE_AUTHORIZATION", "frozen_rule_kind")
    need(all(source[k]==w[k] for k in ("window_id","run_id","package_sha256","strategy_class","pair","starts_at","ends_at"))
         and source["policy_sha256"]==policy["source_window"]["policy_sha256"]
         and source["complete_frozen_window_inventory_required"] is True
         and source["min_closed_references"]==policy["minimum_closed_references"]
         and source["required_sides"]==policy["required_sides"]
         and source["units_required"]=={"amount_unit":"UNKNOWN","price_unit":"QUOTE_PER_BASE","quote_currency":"USDT"},"frozen_rule_source")
    need(target["item"]==int(scope["source_item"]) and type(target["item"]) is int
         and all(target[k]==baseline[b] for k,b in (("raw_stage","stage"),("timerange","timerange"),
             ("pair","pair"),("engine","engine"),("config_sha256","config_sha256"),
             ("result_sha256","original_result_sha256"),("strategy_sha256","strategy_sha256")))
         and target["historical_version"]==scope["historical_version"]
         and target["history_protocol"]==scope["history_protocol"]
         and target["configured_fee_per_leg"]==baseline["baseline_costs"]["fee_rate_per_leg"]
         and target["development_role"]=="HISTORICAL_TRAINING_NOT_OOS"
         and target["slippage_characterization"]=="MISSING_NOT_FILLED_ZERO", "frozen_rule_target")
    need(formula["adverse_bps"]=="max(0, ALL accepted complete nonconflicting PRICE_ONLY references in exact sealed window)"
         and formula["extra_rate"]=="adverse_bps / 10000"
         and formula["conservative_engine_fee"]=="ceil_to_0.000001(original_target_configured_fee + extra_rate)"
         and formula["stress_engine_fee"]=="2 * conservative_engine_fee"
         and formula["engine_rate_precision"]=="0.000001"
         and formula["max_engine_fee_per_leg_including_stress"]==policy["max_fee_per_leg"]=="0.01"
         and formula["guard_exceeded"]=="WAIT_NO_CLIP_NO_TARGET_SWAP"
         and source["min_closed_references"]==2 and source["required_sides"]==["buy","sell"]
         and policy["policy_id"]==rule["rule_id"] and policy["frozen_at"]==rule["declared_at"], "frozen_rule_math")

def policy_from_frozen_rule(rule,baseline,window):
    """Compile a deterministic view, NOT another durably frozen original."""
    _rule_parts(rule,baseline,window)
    body=dict(schema_version=1,kind=P.KIND,policy_id=rule["rule_id"],frozen_at=rule["declared_at"],
        source_window=deepcopy(window),target_sha256=P.target_identity(baseline),
        source_scope={"exchange":baseline["target_scope"]["exchange"],"market":baseline["target_scope"]["market"],
            "engine":baseline["engine"],"pair":baseline["pair"],"order_types":baseline["target_scope"]["order_types"]},
        max_fee_per_leg=rule["formula"]["max_engine_fee_per_leg_including_stress"],stress_multiplier=2,
        minimum_closed_references=rule["source"]["min_closed_references"],required_sides=rule["source"]["required_sides"],
        aggregation="MAX_NONNEGATIVE_ALL_PRICE_ONLY",rounding="CEILING_1E-6_PER_LEG",funding_basis="PRESERVE_FROZEN_NATIVE_DATA",
        source_rule_sha256=P.Q.raw_hash(P.Q.canonical(rule)+b"\n"))
    validate_frozen_rule(body,rule,baseline)
    return dict(body=body,policy_sha256=P.F.digest(body))

def read(root, relative, limit=LIMIT):
    import input_versions as I
    path=I.safe(root,relative)
    need(path.is_file() and not path.is_symlink() and 0<path.stat().st_size<=limit,"file_bound")
    before=path.stat();raw=path.read_bytes();after=path.stat()
    need((before.st_ino,before.st_size,before.st_mtime_ns)==(after.st_ino,after.st_size,after.st_mtime_ns)
         and len(raw)==before.st_size,"file_changed")
    return raw

def document(raw):
    def pairs(items):
        result={}
        for k,v in items:
            need(k not in result,"duplicate_json_key");result[k]=v
        return result
    try:return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:need(False,"json_number"))
    except (ValueError,TypeError) as exc:raise SourceError("cost_runtime_input_json") from exc

def _local_baseline(root,jobs):
    """Read the fixed full D original; Root's 454B receipt is never a substitute."""
    import input_versions as I
    expected=T.TARGET
    matches=[j for j in jobs if j["item"]==expected["item"]]
    need(len(matches)==1,"fixed_original_job")
    job=matches[0]
    need(all(job.get(k)==expected[k] for k in ("candidate_hash","param_id","stage","timerange","historical_version"))
         and job.get("status")=="PACKAGED" and not job.get("cost_context") and not job.get("history_stage_reservation"),"fixed_original_identity")
    raw=read(root,"items/"+expected["item"]+"/result.json")
    need(len(raw)==expected["result_bytes"] and S.digest(raw)==expected["result_sha256"],"fixed_full_result_bytes")
    result=document(raw);bound=result.get("input_binding")
    need(type(bound) is dict and all(result.get(k)==expected[k] for k in
        ("candidate_hash","param_id","stage","timerange","strategy_class","historical_version","history_protocol"))
        and result.get("engine_version")==expected["engine"] and result.get("research_status")=="COMPLETE"
        and result.get("formal_qualification")==expected["formal_qualification"] and result.get("new_forward_evidence") is False,
        "fixed_original_result")
    context=original_context(root,job)
    cfg,rules=context["config"],context["rules"]
    need(S.file_hash(context["config_path"])==expected["config_sha256"]==bound.get("config_sha256")
         and S.digest(rules)==expected["evaluation_sha256"]==bound.get("evaluation_sha256")
         and S.digest(context["data_sha256"])==expected["input_sha256"]
         and context["data_sha256"]==bound.get("data_sha256"),"fixed_input_rules_config")
    strategy=read(root,"strategies/qfthin_"+job["param_id"].lower()+".py")
    need(S.digest(strategy)==expected["strategy_sha256"]==bound.get("strategy_sha256"),"fixed_strategy")
    need(cfg.get("trading_mode")=="futures" and cfg.get("exchange",{}).get("name")=="binance"
         and cfg["exchange"].get("pair_whitelist")==[expected["pair"]] and cfg.get("timeframe","1h")==expected["timeframe"]
         and rules.get("engine",{}).get("version_expected")==expected["engine"],"target_domain")
    types=cfg.get("order_types")
    need(type(types) is dict and all(types.get(k) in ("limit","market") for k in ("entry","exit")),"target_order_types_missing_or_unknown")
    order_types=sorted({types["entry"],types["exit"]})
    need(str(cfg.get("fee"))==expected["fee"] and str(result.get("fees",{}).get("declared"))==expected["fee"]
         and str(result.get("fees",{}).get("doubled"))==expected["fee2"],"fixed_fee")
    need(decision(result.get("main",{}).get("metrics",{}),rules["keep_rules"])==expected["original_decision"],"original_decision")
    import pack_new
    try:pack_new.validate_result(result,expected["item"],expected["param_id"])
    except ValueError as exc:raise SourceError("cost_runtime_original_incomplete") from exc
    identity={"kind":"ACTUALLY_READ_LOCAL_ORIGINAL_CONFIG_RESULT","config_sha256":expected["config_sha256"],
        "result_sha256":expected["result_sha256"],"strategy_sha256":expected["strategy_sha256"]}
    baseline={"candidate_hash":expected["candidate_hash"],"package_sha256":"NOT_APPLICABLE","strategy_sha256":expected["strategy_sha256"],
        "strategy_semantic_sha256":S.semantic_hash(strategy.decode()),"parameters_sha256":P.F.digest({}),
        "input_sha256":expected["input_sha256"],"config_sha256":expected["config_sha256"],
        "evaluation_rules_sha256":expected["evaluation_sha256"],"original_result_sha256":expected["result_sha256"],
        "pair":expected["pair"],"timeframe":expected["timeframe"],"timerange":expected["timerange"],"stage":expected["stage"],
        "engine":expected["engine"],"research_status":"COMPLETE","reserved_oos_timerange":rules["ranges"]["out_of_sample_reserved"],
        "evaluated_cost_profiles":[],"baseline_costs":{"fee_rate_per_leg":expected["fee"],"slippage_assumption_bps":{"open":"UNKNOWN","close":"UNKNOWN"},
            "funding_basis":"PRESERVE_FROZEN_NATIVE_DATA"},
        "target_scope":{"schema_version":1,"exchange":"binance","market":"futures","engine":expected["engine"],"order_types":order_types,
            "fee_source":"NATIVE_TRADE_CONFIG_RATE","evidence_sha256":S.digest(identity),"verification":"CALLER_VERIFIED_TARGET_CONFIGURATION"},
        "development_scope":{"kind":"AUTHORIZED_HISTORICAL_DEVELOPMENT_ONLY","history_protocol":expected["history_protocol"],
            "historical_version":expected["historical_version"],"historical_manifest_sha256":S.file_hash(Path(root)/("freeze/history/"+expected["historical_version"]+".json")),
            "source_item":expected["item"],"source_result_sha256":expected["result_sha256"],"native_cost_handling":"PRESERVE_EXISTING_EXECUTOR_BEHAVIOR_UNKNOWN",
            "target_artifact":"IMMUTABLE_RESEARCH_RESULT_NOT_TRADING_PACKAGE"}}
    original(root,{"baseline":baseline},jobs)
    return baseline

def _proposal_from_source(source,baseline):
    closed=source["closed"];rule=closed["rule"];policy=policy_from_frozen_rule(rule["document"],baseline,closed["window"])
    # Timestamp is the floor-to-microsecond view; exact physical ns are validated
    # and frozen independently in source.binding, never rounded through float.
    committed=datetime(1970,1,1,tzinfo=timezone.utc)+timedelta(microseconds=source["physical_commit_ns"]//1000)
    freeze={"policy_sha256":policy["policy_sha256"],"committed_at":committed.isoformat().replace("+00:00","Z"),
        "source_rule":rule["document"],"source_ref":{k:rule[k] for k in ("ref","bytes","sha256")}}
    freeze["source_ref"]["representation"]="ORIGINAL_WRITER_CANONICAL_DECISION_RULE_BYTES"
    inventory={"body":closed["inventory"]["body"],"source_ref":{**closed["seal_source"],
        "representation":"ROOT_PROTECTED_SEAL_RAW_POINTER_NOT_INVENTORY_BYTES"}}
    arguments=dict(policy=policy,freeze=freeze,baseline=baseline,items=source["items"],inventory=inventory,
        expected_inventory_sha256=closed["inventory"]["sha256"],as_of=source["generated_at"])
    try:proposal=P.propose(**arguments)
    except (ValueError,KeyError,TypeError) as exc:raise SourceError("cost_runtime_source_proposal") from exc
    return arguments,proposal

def _registered(root,job):
    state=S.state_locked(root);supply=state["supply"]
    rows=supply["jobs"]+supply.get("pending_batch",{}).get("jobs",[])
    found=[j for j in rows if j["candidate_hash"]==job.get("candidate_hash")
        and j.get("cost_context")==job.get("cost_context") and j.get("source_protocol")=="ROOT_SEAL_CONTROL_PIN_V3"]
    need(bool(found),"original_writer_registered_context_required")
    return found[0]

def original(root, args, jobs=None):
    """Resolve existing immutable history/input/strategy/result, never rename stage."""
    import input_versions as I
    b=args["baseline"];scope=b.get("development_scope")
    need(b["stage"]=="HISTORICAL_IS" and type(scope) is dict,"historical_scope_required")
    original_item=scope["source_item"]
    matches=[j for j in (S.jobs(root) if jobs is None else jobs) if j["item"]==original_item and j["candidate_hash"]==b["candidate_hash"]]
    need(len(matches)==1,"original_job_required");job=matches[0]
    need(not job.get("cost_context") and job["status"]=="PACKAGED" and not job.get("history_stage_reservation")
         and job["stage"]==b["stage"] and job["timerange"]==b["timerange"]
         and job.get("historical_version")==scope["historical_version"],"original_job_identity")
    raw=read(root,"items/"+original_item+"/result.json");result=document(raw)
    need(S.digest(raw)==b["original_result_sha256"] and result.get("candidate_hash")==b["candidate_hash"]
         and result.get("research_status")=="COMPLETE" and result.get("stage")==b["stage"]
         and result.get("param_id")==job["param_id"] and result.get("item")==original_item
         and result.get("timerange")==b["timerange"] and result.get("engine_version")==b["engine"]
         and result.get("history_protocol")=="R41-history-v1"
         and result.get("historical_version")==scope["historical_version"],"original_result_binding")
    context=original_context(root,job);bound=result["input_binding"]
    strategy=read(root,"strategies/qfthin_"+job["param_id"].lower()+".py")
    need(S.digest(strategy)==b["strategy_sha256"]==job["strategy_sha256"]==bound["strategy_sha256"]
         and S.semantic_hash(strategy.decode())==b["strategy_semantic_sha256"]
         and b["parameters_sha256"]==P.F.digest({})
         and bound["data_sha256"]==context["data_sha256"] and S.digest(context["data_sha256"])==b["input_sha256"]
         and bound["config_sha256"]==b["config_sha256"]==S.file_hash(context["config_path"])
         and bound["evaluation_sha256"]==b["evaluation_rules_sha256"]==S.digest(context["rules"])
         and bound.get("historical_version")==scope["historical_version"]
         and bound.get("history_protocol")=="R41-history-v1"
         and S.file_hash(Path(root)/("freeze/history/"+scope["historical_version"]+".json"))==scope["historical_manifest_sha256"],
         "original_input_strategy_rules")
    fee=P.F.number(str(context["config"].get("fee","UNKNOWN")))
    need(fee==P.F.number(b["baseline_costs"]["fee_rate_per_leg"])
         and Decimal(str(result["fees"]["declared"]))==fee
         and Decimal(str(result["fees"]["doubled"]))==fee*2,"original_fee")
    need(b["baseline_costs"]["slippage_assumption_bps"]=={"open":"UNKNOWN","close":"UNKNOWN"},
         "unknown_native_slippage_must_remain_unknown")
    need(context["config"]["exchange"]["pair_whitelist"]==[b["pair"]]
         and context["config"].get("timeframe","1h")==b["timeframe"],"target_pair_timeframe")
    return job,result,context,strategy

def checked_request(root, jobs=None):
    """r1 caller declarations are not evidence. This legacy entry is closed."""
    raise ValueError("cost_runtime_legacy_caller_request_not_authoritative")

@frozen_state
def emit(root,candidate):
    """Called only by original _finish_intent with Core write ownership."""
    _registered(root,candidate)
    pending=S.state_locked(root)["supply"].get("pending_batch",{}).get("batch",{}).get("candidates",[])
    need(any(S.digest(c)==S.digest(candidate) for c in pending),"exact_original_pending_candidate")
    frozen=candidate["cost_freeze"];relative=frozen["relative"]
    need(re.fullmatch(r"items/[0-9]+/cost",relative) is not None,"frozen_relative")
    files=frozen["files"]
    need(set(files)=={"config.json","rules.json","proposal.json","source.http","source_meta.json","MANIFEST.json"},"frozen_files")
    for name,value in files.items():
        need(type(value) is dict and set(value)=={"base64","bytes","sha256"},"frozen_encoding")
        raw=base64.b64decode(value["base64"],validate=True)
        need(0<len(raw)<=50000 and type(value["bytes"]) is int and value["bytes"]==len(raw) and S.digest(raw)==value["sha256"],"frozen_file_bound")
        S.exclusive(Path(root)/relative/name,raw)
    context=resolve(root,candidate)
    return read(root,"strategies/qfthin_"+candidate["param_id"].lower()+".py")


@frozen_state
def resolve(root,job):
    import input_versions as I
    _registered(root,job)
    pointer=job.get("cost_context")
    need(type(pointer) is dict and set(pointer)==CONTEXT_KEYS and P._hash(pointer["context_id"])
         and P._hash(pointer["manifest_sha256"]) and P._hash(pointer["original_candidate_hash"])
         and re.fullmatch(r"items/[0-9]+/cost",pointer["relative"]) is not None,"context_pointer")
    relative=pointer["relative"]
    manifest_raw=read(root,relative+"/MANIFEST.json",50000);m=document(manifest_raw)
    need(S.digest(manifest_raw)==pointer["manifest_sha256"] and set(m)=={"context_id","identity","files"}
         and m["context_id"]==pointer["context_id"]==S.digest(m["identity"]),"context_manifest")
    identity=m["identity"]
    need(identity["kind"]=="COST_ONLY_DERIVED_CONTEXT_V3_ROOT_SEALED"
         and identity["reevaluation_id"]==pointer["reevaluation_id"]
         and identity["original_candidate_hash"]==pointer["original_candidate_hash"],"context_identity")
    expected_job_key=S.digest({"kind":"COST_ONLY_REEVALUATION_JOB","original_candidate_hash":pointer["original_candidate_hash"],
        "reevaluation_id":pointer["reevaluation_id"]})
    need(job.get("candidate_hash")==expected_job_key,"reevaluation_job_key")
    original_job=identity["original_job"]
    need("cost_context" not in original_job and original_job["candidate_hash"]==pointer["original_candidate_hash"],"context_recursive")
    base=original_context(root,original_job)
    need(job.get("historical_version",original_job["historical_version"])==original_job["historical_version"],"context_history_version")
    need(identity["source_config_sha256"]==S.file_hash(base["config_path"])
         and identity["source_rules_sha256"]==S.digest(base["rules"])
         and identity["source_data_sha256"]==base["data_sha256"],"context_original_changed")
    files={};raw_files={}
    need(set(m["files"])=={"config.json","rules.json","proposal.json","source.http","source_meta.json"},"context_files")
    for name,pin in m["files"].items():
        raw=read(root,relative+"/"+name,50000)
        need(pin=={"bytes":len(raw),"sha256":S.digest(raw)},"context_file_changed")
        raw_files[name]=raw
        if name!="source.http":files[name]=document(raw)
    proposal=files["proposal.json"];cfg=files["config.json"];rules=files["rules.json"]
    source=Prep.replay(raw_files["source.http"],files["source_meta.json"])
    need(source["binding_sha256"]==identity["source_binding_sha256"],"frozen_source_binding")
    frozen_baseline={**deepcopy(proposal["locked_target"]),"evaluated_cost_profiles":[]}
    _,rebuilt_proposal=_proposal_from_source(source,frozen_baseline)
    need(rebuilt_proposal==proposal,"frozen_proposal_recomputed")
    need(proposal["reevaluation_id"]==pointer["reevaluation_id"]
         and proposal["original_candidate_hash"]==pointer["original_candidate_hash"]
         and proposal["target_sha256"]==identity["target_sha256"] and rules==base["rules"],"context_rules_or_proposal")
    rate=proposal["engine_profile"]["conservative_rate_per_leg"]
    expected=deepcopy(base["config"]);expected["fee"]=float(Decimal(rate))
    need(cfg==expected and S.digest(base["config"])==identity["source_config_semantic_sha256"],"context_only_fee_change")
    need(job.get("stage",identity["stage"])==identity["stage"]
         and job.get("timerange",identity["timerange"])==identity["timerange"],"context_stage_or_interval")
    source_result=read(root,"items/"+identity["source_item"]+"/result.json")
    need(S.digest(source_result)==identity["source_result_sha256"],"context_source_result_changed")
    return {**base,"config_path":Path(root)/relative/"config.json","config":cfg,"rules":rules,
        "cost_context":deepcopy(pointer),"cost_proposal":proposal,"cost_source_result":document(source_result)}


def reserve_locked(root,state):
    """One exact original pending_batch transaction; no second job store."""
    root_source,capture=Prep.read_current(root)
    if root_source is None:return capture
    baseline=_local_baseline(root,state["supply"]["jobs"])
    args,proposal=_proposal_from_source(root_source,baseline)
    if proposal["status"]!="PROPOSED_NOT_RESERVED":return {"state":proposal["status"],"applied":0}
    jobs=state["supply"]["jobs"]
    seen=[j for j in jobs if j.get("reevaluation_id")==proposal["reevaluation_id"]]
    if seen:return {"state":"ALREADY_RESERVED","job":seen[0],"applied":0}
    import continuing_plan as Continuing
    if not Continuing._authorized(root,state):return {"state":"WAIT_EXISTING_CONTINUING_OWNER","applied":0}
    slot=args["policy"]["body"].get("source_rule_sha256",proposal["policy_sha256"])
    if any(j.get("cost_rule_slot")==slot for j in jobs):
        return {"state":"WAIT_FROZEN_RULE_SINGLE_SLOT_ALREADY_CONSUMED","applied":0}
    if any(j["status"] in ("RESERVED","STARTING","RESEARCHING","RECONCILE_REQUIRED","RESULT_READY","PACK_ERROR") for j in jobs):
        return {"state":"WAIT_EXISTING_CORE_JOB","applied":0}
    source,result,base,strategy=original(root,args,jobs)
    numbers=[int(p.name) for p in (Path(root)/"items").iterdir() if p.is_dir() and p.name.isdigit()]
    item=str(max(numbers+[int(j["item"]) for j in jobs]+[0])+1)
    batches=[int(m[1]) for p in (Path(root)/"freeze").glob("batch*.json") if (m:=re.fullmatch(r"batch([0-9]+)\.json",p.name))]
    number=max(batches+[9])+1;relative="items/"+item+"/cost"
    config=deepcopy(base["config"]);config["fee"]=float(Decimal(proposal["engine_profile"]["conservative_rate_per_leg"]))
    wire=capture.pop("wire")
    files={"config.json":S.canonical(config)+b"\n","rules.json":S.canonical(base["rules"])+b"\n",
        "proposal.json":S.canonical(proposal)+b"\n","source.http":wire,"source_meta.json":S.canonical(capture)+b"\n"}
    identity={"kind":"COST_ONLY_DERIVED_CONTEXT_V3_ROOT_SEALED","reevaluation_id":proposal["reevaluation_id"],
        "source_binding_sha256":root_source["binding_sha256"],
        "original_candidate_hash":source["candidate_hash"],"source_item":source["item"],
        "source_result_sha256":args["baseline"]["original_result_sha256"],"target_sha256":proposal["target_sha256"],
        "original_job":{k:source[k] for k in ("candidate_hash","historical_version","stage","timerange")},
        "source_config_sha256":S.file_hash(base["config_path"]),"source_config_semantic_sha256":S.digest(base["config"]),
        "source_rules_sha256":S.digest(base["rules"]),"source_data_sha256":base["data_sha256"],
        "stage":source["stage"],"timerange":source["timerange"]}
    context_id=S.digest(identity)
    manifest={"context_id":context_id,"identity":identity,"files":{n:{"bytes":len(raw),"sha256":S.digest(raw)} for n,raw in files.items()}}
    manifest_raw=S.canonical(manifest)+b"\n";files["MANIFEST.json"]=manifest_raw
    pointer=dict(context_id=context_id,manifest_sha256=S.digest(manifest_raw),relative=relative,
        reevaluation_id=proposal["reevaluation_id"],original_candidate_hash=source["candidate_hash"])
    # This key identifies a reevaluation job, never a new strategy/mechanism.
    key=S.digest({"kind":"COST_ONLY_REEVALUATION_JOB","original_candidate_hash":source["candidate_hash"],
        "reevaluation_id":proposal["reevaluation_id"]})
    job={"item":item,"param_id":source["param_id"],"stage":source["stage"],"timerange":source["timerange"],
        "candidate_hash":key,"original_candidate_hash":source["candidate_hash"],"reevaluation_id":proposal["reevaluation_id"],
        "research_purpose":"COST_ONLY_REEVALUATION","batch_id":"B"+str(number),"status":"RESERVED","reserved_at":S.now(),
        "source_protocol":"ROOT_SEAL_CONTROL_PIN_V3","numeric_profile_sha256":proposal["numeric_profile_sha256"],
        "cost_rule_slot":slot,"resource_scope":"EXISTING_R41_CONTINUING_OWNER_SINGLE_JOB_ORIGINAL_GUARDS",
        "strategy_sha256":S.digest(strategy),"data_sha256":base["data_sha256"],"config_sha256":S.digest(files["config.json"]),
        "evaluation_sha256":S.digest(base["rules"]),"historical_version":source["historical_version"],
        "history_protocol":"R41-history-v1","cost_context":pointer,"parent_feedback":None}
    candidate={**job,"cost_freeze":{"relative":relative,"files":{n:{"base64":base64.b64encode(v).decode(),"bytes":len(v),"sha256":S.digest(v)} for n,v in files.items()}}}
    batch={"batch_id":job["batch_id"],"generator":"COST_ONLY_REEVALUATION_ORIGINAL_WRITER",
        "declared_before_execution":True,"declared_at_utc":S.now(),"candidates":[candidate],
        "parent_batch":state["supply"].get("last_batch"),"budget":{"single_job":True,"max_items_per_batch":1},
        "selection_rule":"EXACT_FROZEN_TARGET_SENSITIVITY_NO_NEW_STRATEGY_NO_OOS"}
    state["supply"]["pending_batch"]={"number":number,"batch":batch,"jobs":[job]}
    S.save_state(root,state)
    S._finish_intent(root,state)
    return {"state":"RESERVED_NOT_APPLIED","job":job,"applied":0}


def poll(root):
    source,report=Prep.read_current(root)
    if source is None:return report
    with S.lock(Path(root)/"state/.core-write.lock"):
        state=S.state_locked(root);S._finish_intent(root,state)
        return reserve_locked(root,state)


def admission(root,job):
    import continuing_plan as Continuing
    state=S.load(Path(root)/"state/continuation.json",{})
    if not Continuing._authorized(root,state):return {"ok":False,"reason":"COST_WAIT_EXISTING_CONTINUING_OWNER"}
    resolve(root,job)
    return {"ok":True,"resource_scope":"EXISTING_LOOP_GUARDS_SINGLE_JOB_7_STAGES_MAX_300S_EACH_NOT_OLD_HISTORY_BUDGET"}


def result_context(result):
    bound=result.get("input_binding",{});pointer=bound.get("cost_context")
    if pointer is None:return {}
    need(result.get("cost_context")==pointer and result.get("original_candidate_hash")==pointer["original_candidate_hash"],"result_context")
    return {"cost_context":pointer,"stage":result["stage"]}

def decision(metrics,rule):
    keep=(isinstance(metrics.get("trades"),int) and metrics["trades"]>=rule.get("min_trades",20)
        and isinstance(metrics.get("Absolute profit"),(int,float)) and metrics["Absolute profit"]>rule.get("min_profit_total_abs_usdt",0)
        and isinstance(metrics.get("Profit factor"),(int,float)) and metrics["Profit factor"]>=rule.get("min_profit_factor",1.05)
        and isinstance(metrics.get("Absolute drawdown"),(int,float)) and metrics["Absolute drawdown"]<=rule.get("max_drawdown_abs_usdt",50))
    return "KEEP" if keep else "TEST"

def attach(result,context):
    if not context.get("cost_context"):return
    result["cost_context"]=deepcopy(context["cost_context"])
    result["input_binding"]["cost_context"]=deepcopy(context["cost_context"])
    result["original_candidate_hash"]=context["cost_context"]["original_candidate_hash"]
    expected=context["cost_proposal"]["engine_profile"]
    need(Decimal(str(result["fees"]["declared"]))==Decimal(expected["conservative_rate_per_leg"])
         and Decimal(str(result["fees"]["doubled"]))==Decimal(expected["stress_rate_per_leg"]),"runner_fee")
    old=context["cost_source_result"];rule=context["rules"]["keep_rules"]
    old_metrics=old["main"].get("metrics",{});new_metrics=result["main"].get("metrics",{})
    before,after=decision(old_metrics,rule),decision(new_metrics,rule)
    result["cost_reevaluation"]={"kind":P.KIND,"reevaluation_id":context["cost_context"]["reevaluation_id"],
        "original_candidate_hash":result["original_candidate_hash"],"configured_original_fee":context["cost_proposal"]["configured_fee_rate_per_leg"],
        "benchmark_surcharge_rate_unrounded":context["cost_proposal"]["benchmark_surcharge_rate_unrounded"],
        "actual_engine_parameter":deepcopy(expected),"original_decision":before,"reevaluated_decision":after,
        "metrics_different":old_metrics!=new_metrics,"decision_different":before!=after,
        "native_slippage_model":"UNKNOWN_UNCHANGED","native_funding_application":"UNKNOWN_UNCHANGED",
        "live_slippage_measured":False,"new_strategy":False,"new_forward_evidence":False,
        "formal_qualification":"NOT_EVALUATED","applied":0,"G2":"UNPROVEN",
        "completion_gate":"ORIGINAL_UNIQUE_RECEIPT_AND_MATERIAL_DECISION_AUDIT_REQUIRED"}
