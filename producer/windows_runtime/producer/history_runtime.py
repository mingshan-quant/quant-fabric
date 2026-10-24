"""R41 historical inputs inside the original loop/intent/state, inactive by default.

activate() is local Main maintenance, never a remote command or issuer. Its
reviewed request pins real data, old-trial inventory and existing authority.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import math
from pathlib import Path
import re
import supply_core as S
import historical_research_v1 as H

VERSION = "R41-history-v1"
CAP = 64 * 1024**2
# Field scan 2026-10-24T21:34:47Z found a 16 ms maximum in the frozen slice.
# Validate one-to-one UTC settlement slots without rewriting source timestamps.
# A larger offset still fails closed; this is not a general data repair rule.
FUNDING_TIMESTAMP_JITTER_MS = 16
# Exact original received R41 Owner command; this is a scope/provenance anchor,
# not a credential. Only Main's existing trusted local maintenance/release path
# may call activate(); there is no new remote authorization entry.
OWNER_R41_SHA256 = "2de0d46096f8b5e8d3a44c90aadcc82ffe7cd3b22884d35cfe60ef0002f3eec0"


def unexpired(request):
    if "expires_at" not in request:
        return True  # Continuing Owner authority does not acquire a new TTL.
    try:
        end=datetime.fromisoformat(request["expires_at"].replace("Z","+00:00"))
        return end.tzinfo is not None and end > datetime.now(timezone.utc)
    except (KeyError,ValueError,AttributeError):
        return False


def authority_error(root, request):
    if request.get("authority") != {"kind":"R41_CONTINUING_OWNER","source_sha256":OWNER_R41_SHA256}:
        return "history_authority_source_unknown"
    if not unexpired(request):return "history_authority_expired"
    try:
        # Reuse existing receipts if supplied; do not require new local files or
        # a new Owner approval merely to restate this already received order.
        if request.get("review_receipt") is not None:pinned(root,request["review_receipt"])
        if request.get("resource_receipt") is not None:
            resource=S.load(pinned(root,request["resource_receipt"]))
            if resource.get("status") in {"REVOKED","EXPIRED","DENIED","DISABLED"}:
                return "history_resource_inactive"
            validity=resource.get("validity",{})
            for obj in (resource,validity if isinstance(validity,dict) else {}):
                for field in ("expires_at","valid_until","not_after"):
                    if field in obj and not unexpired({"expires_at":obj[field]}):
                        return "history_resource_expired"
    except (OSError,ValueError,KeyError,TypeError):
        return "history_authority_evidence_invalid"
    return None


def safe(root, relative):
    root = Path(root).resolve()
    path = root / relative
    if not path.resolve().is_relative_to(root):
        raise ValueError("history_path")
    current = path
    while current != root:
        if current.is_symlink(): raise ValueError("history_symlink")
        current = current.parent
    return path


def pinned(root, entry):
    if type(entry) is not dict or not H.HEX.fullmatch(str(entry.get("sha256", ""))):
        raise ValueError("history_source_pin")
    path = safe(root, entry["path"])
    if S.file_hash(path) != entry["sha256"]:
        raise ValueError("history_source_changed")
    return path


def trial_inventory(root, entry):
    path = pinned(root, entry)
    value = S.load(path)
    if value.get("complete") is not True or type(value.get("cumulative_search_count")) is not int:
        raise ValueError("history_old_trials_incomplete")
    rows = value.get("trials", [])
    if type(rows) is not list:
        raise ValueError("history_old_trial_count")
    recorded, seen, row_hashes, unique = set(), set(), {}, set()
    trial_bindings = {}
    for row in rows:
        param, pair = row["param_id"], row["pair"]
        if pair not in H.PAIRS or not re.fullmatch(r"[A-Za-z0-9_]{1,80}", param):
            raise ValueError("history_old_trial_identity")
        source = safe(root, "strategies/qfthin_" + param.lower() + ".py")
        if S.file_hash(source) != row["strategy_sha256"]:
            raise ValueError("history_old_strategy_changed")
        recorded.add((param, row["stage"], row["timerange"]))
        row_hashes[(param,row["stage"],row["timerange"])]=row["strategy_sha256"]
        # Package revisions/retransmission records are not new research trials.
        # Prefer the original trial ID. Missing IDs use evaluation identity,
        # never package/receipt hash, record time or parameter alias alone.
        trial_id=row.get("trial_id") or row.get("item")
        if trial_id is not None:
            trial_key = str(trial_id)
            evaluation_binding = S.digest({k:row.get(k) for k in ("pair","stage","timerange","strategy_sha256",
                "input_version","data_sha256","config_sha256","evaluation_sha256","engine_version")})
            if trial_key in trial_bindings and trial_bindings[trial_key] != evaluation_binding:
                raise ValueError("history_old_trial_identity_conflict")
            trial_bindings[trial_key] = evaluation_binding
            unique.add(S.digest({"original_trial_id":trial_key}))
        else:
            unique.add(S.digest({k:row.get(k) for k in ("pair","stage","timerange","strategy_sha256",
                "input_version","data_sha256","config_sha256","evaluation_sha256","engine_version")}))
        seen.add(H.candidate_identity_key(pair, H.mechanism_semantic_hash(source.read_text(encoding="utf-8"))))
    attempted = S.legacy_attempts(root)
    old_jobs=S.load(Path(root)/"state/continuation.json", {}).get("supply", {}).get("jobs", [])
    attempted.update((j["param_id"], j["stage"], j["timerange"]) for j in old_jobs)
    if not attempted <= recorded or value["cumulative_search_count"] < len(attempted):
        raise ValueError("history_old_trials_missing")
    if value["cumulative_search_count"] < len(unique) or ("unique_trial_count" in value and
            (type(value["unique_trial_count"]) is not int or value["unique_trial_count"]!=len(unique))):
        raise ValueError("history_old_unique_trial_count")
    ledger=Path(root)/"records/qfthin_research.jsonl"
    observed_records=0
    if ledger.exists():
        import json
        with ledger.open(encoding="utf-8") as stream:
            observed_records=sum(json.loads(line).get("classification")=="RESEARCH_ITEM" for line in stream)
    record_count=value.get("record_count",max(len(rows),observed_records))
    if type(record_count) is not int or record_count<max(len(rows),observed_records):
        raise ValueError("history_old_record_count")
    if any(row_hashes[(j["param_id"],j["stage"],j["timerange"])]!=j["strategy_sha256"] for j in old_jobs):
        raise ValueError("history_old_job_strategy_mismatch")
    return dict(value,record_count=record_count,unique_trial_count=len(unique)), seen


def selected_data(root, pair, expected, cfg):
    """Read fixed original datadir; select exact old IS+240h, reject gaps."""
    start, end = H._interval(H.IS_RANGE)
    left = int((start-timedelta(hours=240)).timestamp()*1000)
    right = int(end.timestamp()*1000)
    base = Path(cfg["datadir"]) / "futures"
    prefix = pair.replace("/", "_").replace(":", "_")
    output, binding = {}, {"pair": pair, "timeframe": "1h", "interval": H.IS_RANGE, "preheat_hours": 240}
    for kind in ("futures", "mark", "funding_rate"):
        name = prefix + "-1h-" + kind + ".json"
        path = base / name
        if path.is_symlink() or base.is_symlink() or not 0 < path.stat().st_size <= CAP:
            raise ValueError("history_data_file_bound")
        raw = path.read_bytes()
        if expected.get(name) != {"sha256": S.digest(raw), "bytes": len(raw)}:
            raise ValueError("history_actual_data_pin")
        import json
        rows = json.loads(raw)
        if type(rows) is not list or not rows or len(rows)>500000:
            raise ValueError("history_data_rows")
        step = 8*3600000 if kind == "funding_rate" else 3600000
        previous, selected, selected_slots, offsets = None, [], [], []
        for row in rows:
            if (type(row) is not list or len(row) not in ((2,6) if kind=="funding_rate" else (6,))
                    or type(row[0]) is not int
                    or any(type(x) not in (int,float) or not math.isfinite(x) for x in row)
                    or (previous is not None and row[0] <= previous)):
                raise ValueError("history_data_schema")
            previous = row[0]
            slot = ((row[0]+step//2)//step)*step if kind=="funding_rate" else row[0]
            offset = row[0]-slot
            if left <= slot < right:
                # The full source stays hash-pinned/schema-checked. Alignment
                # qualifies only rows consumed by this frozen historical slice;
                # e.g. the observed 26 ms August row is outside this study.
                if ((kind=="funding_rate" and abs(offset)>FUNDING_TIMESTAMP_JITTER_MS)
                        or (kind!="funding_rate" and row[0]%step)):
                    raise ValueError("history_data_timestamp_alignment")
                selected.append(row)
                selected_slots.append(slot)
                offsets.append(offset)
        if selected_slots != list(range(left,right,step)) or len({len(r) for r in selected}) != 1:
            raise ValueError("history_data_gap")
        output[name] = S.canonical(selected)+b"\n"
        binding[kind] = {"interval_sha256":S.digest(output[name]), "rows":len(selected),
                         "complete":True,"closed":True,"fabricated":False,
                         "timestamp_policy":"RAW_MS_16MS_SETTLEMENT_SLOT" if kind=="funding_rate" else "EXACT_UTC_GRID",
                         "raw_timestamps_modified":False,"raw_offset_min_ms":min(offsets),
                         "raw_offset_max_ms":max(offsets),"raw_offset_nonzero_rows":sum(x!=0 for x in offsets)}
    return output, binding


def activate(root, request):
    """Freeze a locally reviewed request; actual bytes are checked before enable."""
    root = Path(root).resolve()
    if request.get("version") != VERSION or request.get("engine_version") != "2026.9":
        raise ValueError("history_request_scope")
    fault=authority_error(root,request)
    if fault:raise ValueError(fault)
    rules_path = pinned(root, request["rules"])
    config_path = pinned(root, request["config"])
    if rules_path != safe(root,"freeze/rules.json") or config_path != safe(root,"config/qfthin_bt.json"):
        raise ValueError("history_original_basis")
    cfg, rules = S.load(config_path), S.load(rules_path)
    if rules["ranges"]["in_sample"] != H.IS_RANGE or rules["ranges"]["out_of_sample_reserved"] != H.OLD_OOS:
        raise ValueError("history_original_ranges")
    if cfg.get("timeframe") != "1h" or cfg.get("trading_mode") != "futures" or rules["engine"]["version_expected"] != "2026.9":
        raise ValueError("history_original_engine")
    budget = request["budget"]
    for name, cap in (("cpu_seconds",7200),("wall_seconds",10800),("max_candidates",36)):
        if type(budget.get(name)) is not int or not 0 < budget[name] <= cap:
            raise ValueError("history_budget")
    with S.lock(root/"state/.core-write.lock"):
        state = S.state_locked(root)
        if state.get("historical_research"):
            if state["historical_research"]["request_sha256"] != S.digest(request):
                raise ValueError("history_plan_already_frozen")
            return state["historical_research"]["version"]
        inventory, seen = trial_inventory(root, request["old_trials"])
        data, payloads = {}, {}
        for pair, pins in request["pairs"].items():
            if pair not in H.PAIRS: raise ValueError("history_pair")
            payloads[pair], data[pair] = selected_data(root, pair, pins, cfg)
        plan = H.candidate_specs(data, rules["costs"], "2026.9", S.render, seen_candidate_keys=seen)
        # Old same mechanisms can be controls, never renamed new candidates.
        mechanisms = [c for c in plan["candidates"] if c["counts_as_new_candidate"]]
        if not mechanisms: raise ValueError("history_no_unseen_mechanisms")
        controls = [c for c in plan["candidates"] if c["identity"]["arm_role"]=="CONTROL"]
        candidates = (mechanisms+controls)[:budget["max_candidates"]]
        identity = {"request":request,"data":data,"source_module_sha256":S.file_hash(Path(__file__)),
                    "strategy_module_sha256":S.file_hash(Path(H.__file__)),
                    "candidates":[{k:v for k,v in c.items() if k!="source"} for c in candidates],
                    "old_cumulative_search_count":inventory["cumulative_search_count"],
                    "old_record_count":inventory["record_count"],"old_unique_trial_count":inventory["unique_trial_count"]}
        version = S.digest(identity)
        contexts = {}
        for pair in data:
            base = safe(root,"data/historical_versions/"+version+"/"+pair.split("/")[0])
            derived, frozen_rules = deepcopy(cfg), deepcopy(rules)
            derived["datadir"] = str(base)
            derived["exchange"]["pair_whitelist"] = [pair]
            frozen_rules["historical_research"] = {"version":VERSION,"five_folds":H.folds(),"old_oos_excluded":H.OLD_OOS,
                                                    "new_forward_evidence":False,"formal_qualification":"NOT_EVALUATED"}
            S.exclusive(base/"config.json",S.canonical(derived)+b"\n")
            S.exclusive(base/"rules.json",S.canonical(frozen_rules)+b"\n")
            for name, raw in payloads[pair].items(): S.exclusive(base/"futures"/name,raw)
            contexts[pair] = {"relative":str(base.relative_to(root)),"config_sha256":S.file_hash(base/"config.json"),
                              "rules_sha256":S.file_hash(base/"rules.json"),
                              "data_sha256":{n:S.digest(raw) for n,raw in payloads[pair].items()}}
        manifest = {"version":version,"identity":identity,"contexts":contexts,"candidates":candidates}
        manifest_raw=S.canonical(manifest)+b"\n"
        if len(manifest_raw)>S.MAX_STATE: raise ValueError("history_manifest_bound")
        S.exclusive(safe(root,"freeze/history/"+version+".json"),manifest_raw)
        state["historical_research"] = {"version":version,"request_sha256":S.digest(request),"enabled":True,
                                        "manifest_sha256":S.digest(manifest_raw),
                                        "activated_at":S.now(),"old_cumulative_search_count":inventory["cumulative_search_count"],
                                        "old_record_count":inventory["record_count"],"old_unique_trial_count":inventory["unique_trial_count"],
                                        "cumulative_search_count":inventory["cumulative_search_count"]}
        S.save_state(root,state)
        return version


def manifest(root, version):
    if type(version) is not str or not H.HEX.fullmatch(version): raise ValueError("history_version")
    path=safe(root,"freeze/history/"+version+".json")
    active=S.load(Path(root)/"state/continuation.json",{}).get("historical_research",{})
    if active.get("version")!=version or active.get("manifest_sha256")!=S.file_hash(path):
        raise ValueError("history_manifest_pin")
    value = S.load(path)
    if not value or value["version"] != version or S.digest(value["identity"]) != version:
        raise ValueError("history_manifest_identity")
    if (value["identity"]["source_module_sha256"] != S.file_hash(Path(__file__))
            or value["identity"]["strategy_module_sha256"] != S.file_hash(Path(H.__file__))):
        raise ValueError("history_loaded_source_changed")
    return value


def context(root, job):
    m = manifest(root,job["historical_version"])
    matches = [c for c in m["candidates"] if c["candidate_hash"] == job.get("candidate_hash")]
    if len(matches)!=1: raise ValueError("history_candidate_binding")
    c = matches[0]; binding=m["contexts"][c["identity"]["pair"]]
    base=safe(root,binding["relative"])
    if S.file_hash(base/"config.json")!=binding["config_sha256"] or S.file_hash(base/"rules.json")!=binding["rules_sha256"]:
        raise ValueError("history_frozen_basis_changed")
    for name, sha in binding["data_sha256"].items():
        if S.file_hash(base/"futures"/name)!=sha: raise ValueError("history_frozen_data_changed")
    if job.get("timerange") and job["timerange"]!=H.IS_RANGE: raise ValueError("history_job_range")
    return {"config_path":base/"config.json","config":S.load(base/"config.json"),"rules":S.load(base/"rules.json"),
            "data_sha256":binding["data_sha256"],"input_version":None,"historical_version":m["version"],"history_candidate":c}


def available(root, state):
    active=state.get("historical_research",{})
    if not active.get("enabled"): return [],None
    import input_versions as I
    wait=I.make_plan(root)
    if wait.get("reason")!="WAIT_TWO_UNUSED_CLOSED_UTC_DAYS": return [],None
    m=manifest(root,active["version"])
    fault=authority_error(root,m["identity"]["request"])
    if fault:
        state["historical_wait"]={"reason":fault.upper(),"checked_at":S.now(),"next_check_seconds":60}
        return [],m
    budget=m["identity"]["request"]["budget"]
    charges=[x for j in state["supply"]["jobs"] if j.get("historical_version")==active["version"] for x in j.get("history_stage_charges",{}).values()]
    if (sum(x["wall_seconds"] for x in charges)>=budget["wall_seconds"]
            or sum(x["cpu_seconds"] for x in charges)>=budget["cpu_seconds"]):
        state["historical_wait"]={"reason":"HISTORY_BUDGET_EXHAUSTED","checked_at":S.now(),"next_check_seconds":60}
        return [],m
    seen={j["candidate_hash"] for j in state["supply"]["jobs"]}
    selected=[c for c in m["candidates"] if c["candidate_hash"] not in seen]
    if not selected:
        state["historical_wait"]={"reason":"HISTORY_SEARCH_EXHAUSTED","checked_at":S.now(),"next_check_seconds":60,
                                  "release_condition":"separately frozen untried mechanism or actual new data; never repeat"}
    return selected,m


def source(root, version, candidate_hash):
    m=manifest(root,version)
    c=next(c for c in m["candidates"] if c["candidate_hash"]==candidate_hash)
    raw=c["source"].encode("utf-8")
    if S.digest(raw)!=c["source_sha256"]: raise ValueError("history_source_identity")
    return raw


def replenish_locked(root, state, *, parent_feedback=None, limit=3):
    """Caller owns original core write lock; original intent publishes every job."""
    # History is independent research, not application of a result's content.
    # Leave actual feedback pending for its legal unchanged-parameter successor.
    if parent_feedback is not None:
        return []
    choices,m=available(root,state)
    if not choices: return []
    ordered=[]
    for family in H.FAMILIES:
        row=next((c for c in choices if c["identity"]["family"]==family),None)
        if row: ordered.append(row)
    ordered.extend(c for c in choices if c not in ordered)
    choices=ordered[:max(1,min(limit,3))]
    numbers=[int(p.stem[5:]) for p in (Path(root)/"freeze").glob("batch*.json") if p.stem[5:].isdigit()]
    number=max(numbers+[9])+1
    supply=state["supply"]
    items=[int(j["item"]) for j in supply["jobs"]]
    items += [int(p.name) for p in (Path(root)/"items").glob("*") if p.is_dir() and p.name.isdigit()]
    start=max(items+[0])+1
    candidates,jobs=[],[]
    for offset,c in enumerate(choices):
        ctx=context(root,{"historical_version":m["version"],"candidate_hash":c["candidate_hash"]})
        lineage={"historical_version":m["version"],"history_protocol":VERSION,
                 "candidate_identity_key":c["candidate_identity_key"],"question_key":c["question_key"],
                 "counts_as_new_candidate":c["counts_as_new_candidate"]}
        candidates.append({"param_id":c["param_id"],"strategy":"QFThin"+c["param_id"],"family":c["identity"]["family"],
                           "candidate_hash":c["candidate_hash"],"strategy_sha256":c["source_sha256"],
                           "timerange":H.IS_RANGE,**lineage})
        jobs.append({"item":str(start+offset),"param_id":c["param_id"],"stage":"HISTORICAL_IS","timerange":H.IS_RANGE,
                     "candidate_hash":c["candidate_hash"],"batch_id":"B"+str(number),"status":"RESERVED","reserved_at":S.now(),
                     "strategy_sha256":c["source_sha256"],"data_sha256":ctx["data_sha256"],
                     "config_sha256":S.file_hash(ctx["config_path"]),"evaluation_sha256":S.digest(ctx["rules"]),
                     "parent_feedback":parent_feedback,**lineage})
    batch={"batch_id":"B"+str(number),"declared_before_execution":True,"declared_at_utc":S.now(),"generator":VERSION,
           "parent_batch":supply["last_batch"] or "B9","parent_feedback":parent_feedback,"historical_version":m["version"],
           "selection_rule":"FROZEN_UNSEEN_HISTORY_MECHANISMS_DURING_LEGAL_INPUT_WAIT","frozen_range":H.IS_RANGE,
           "candidates":candidates,"budget":{"single_job":True,"max_items_per_batch":len(jobs),
             "study":m["identity"]["request"]["budget"]}}
    supply["pending_batch"]={"number":number,"batch":batch,"jobs":jobs}
    S.save_state(root,state)
    S._finish_intent(root,state)
    return jobs


def reserve_stage(root, job, tag, binding):
    with S.lock(Path(root)/"state/.core-write.lock"):
        state=S.state_locked(root); active=state.get("historical_research",{})
        if not active.get("enabled") or active["version"]!=job["historical_version"]:
            raise ValueError("history_disabled")
        m=manifest(root,active["version"]); budget=m["identity"]["request"]["budget"]
        fault=authority_error(root,m["identity"]["request"])
        if fault:raise ValueError(fault)
        jobs=[j for j in state["supply"]["jobs"] if j.get("historical_version")==active["version"]]
        current=next(j for j in jobs if j["candidate_hash"]==job["candidate_hash"])
        # EXITED receipts are reused before reaching reserve_stage(). A charged
        # stage with a missing receipt is unknown, never permission to recompute.
        if tag in current.get("history_stage_charges", {}):
            raise ValueError("history_stage_already_charged_reconcile_required")
        charges=[x for j in jobs for x in j.get("history_stage_charges",{}).values()]
        reservation=current.get("history_stage_reservation")
        if reservation:
            if reservation["tag"]!=tag or reservation["binding"]!=binding: raise ValueError("history_stage_reservation_conflict")
            return reservation
        if any(j.get("history_stage_reservation") for j in jobs): raise BlockingIOError("history_prior_stage_unsettled")
        wall=budget["wall_seconds"]-sum(x["wall_seconds"] for x in charges)
        cpu=budget["cpu_seconds"]-sum(x["cpu_seconds"] for x in charges)
        if wall<=0 or cpu<=0: raise BlockingIOError("history_budget_exhausted")
        reservation={"tag":tag,"binding":binding,"wall_seconds":min(300,wall),"cpu_seconds":cpu,"reserved_at":S.now()}
        if not current.get("history_trial_started"):
            current["history_trial_started"]=True
            active["cumulative_search_count"]+=1
        current["history_stage_reservation"]=reservation; S.save_state(root,state)
        return reservation


def admission(root, job):
    state=S.load(Path(root)/"state/continuation.json",{})
    active=state.get("historical_research",{})
    if not active.get("enabled") or active.get("version")!=job["historical_version"]:
        return {"ok":False,"reason":"HISTORY_DISABLED"}
    m=manifest(root,job["historical_version"])
    fault=authority_error(root,m["identity"]["request"])
    if fault:return {"ok":False,"reason":fault.upper()}
    budget=m["identity"]["request"]["budget"]
    charges=[x for j in state["supply"]["jobs"] if j.get("historical_version")==active["version"] for x in j.get("history_stage_charges",{}).values()]
    if any(sum(c[k] for c in charges)>=budget[k] for k in ("cpu_seconds","wall_seconds")):
        return {"ok":False,"reason":"HISTORY_BUDGET_EXHAUSTED"}
    return {"ok":True}


def recover_exited_stage(root, job):
    """Caller has proven the original runner PID+birth is no longer alive."""
    reservation=job["history_stage_reservation"]
    receipt=S.load(Path(root)/"items"/job["item"]/(reservation["tag"]+".execution.json"),{})
    if receipt.get("status")!="EXITED" or receipt.get("binding")!=reservation["binding"]:
        return False
    settle_stage(root,job,reservation["tag"],reservation["binding"],receipt["result"])
    return True


def settle_stage(root, job, tag, binding, result):
    with S.lock(Path(root)/"state/.core-write.lock"):
        state=S.state_locked(root)
        current=next(j for j in state["supply"]["jobs"] if j["candidate_hash"]==job["candidate_hash"])
        charges=current.setdefault("history_stage_charges",{})
        charge={"binding":binding,"cpu_seconds":result.get("cpu_seconds_budget_charge",result["cpu_seconds"]),
                "observed_cpu_seconds":result["cpu_seconds"],"wall_seconds":result["wall_seconds"]}
        if tag in charges:
            if charges[tag]!=charge: raise ValueError("history_stage_charge_changed")
            return
        reservation=current.get("history_stage_reservation")
        if not reservation or reservation["tag"]!=tag or reservation["binding"]!=binding:
            raise ValueError("history_stage_charge_without_reservation")
        if any(type(charge[k]) not in (int,float) or not math.isfinite(charge[k]) or charge[k]<0 for k in ("cpu_seconds","wall_seconds")):
            raise ValueError("history_stage_usage_unknown")
        charges[tag]=charge; current.pop("history_stage_reservation"); S.save_state(root,state)
