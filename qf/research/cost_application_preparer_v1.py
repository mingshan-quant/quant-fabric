"""Fixed Root-seal reader through the existing modern HTTPS status cache.

No caller document/proof/expected-hash/reader parameters. Authentication remains
the original protected refresh/CA pipeline and Main's fixed Root adoption;
cache hashes alone do not reauthenticate TLS. replay() is archive integrity,
not an alternative source or an entry to reserve.
"""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
import re
import feedback_state as FS
import supply_core as S
import cost_quote_window_v2 as Q
import consume_cost_quote_v2 as Receiver
import cost_application_target_v1 as T

class SourceError(ValueError):pass

MODERN_FIELDS={"source_representation","http_content_encoding","http_wire_bytes","http_wire_sha256",
    "logical_bytes","logical_sha256","http_wire_ref","logical_ref"}
CLOSED_KEYS={"schema_version","kind","representation","window","coverage","inventory","rule","source_complete","application_readiness","seal_source"}
MEMBER_KEYS={"cost_sample_key","reference_id","selection_sha256","economic_sha256","root_source_sha256"}
OLD_RULE="2fb80c1e366fc82282ba5f26e8d08beef15f59826e57087403d935a867dfe761"
OLD_POLICY="82bf4d7ca01c91fb70d276f6c272645afe1044401a3ac1b9d44c872327953344"
OLD_PACKAGE="3ab83b1ebb2a9e95bfc9c236ea26b080ab001749f7dc25f203618e7ff3b5b10e"
HEX=re.compile(r"[0-9a-f]{64}\Z")

def need(ok,reason):
    if not ok:raise SourceError("cost_source_"+reason)

def mapping(value,keys,reason):
    need(type(value) is dict and set(value)==set(keys),reason);return value

def ns(at):
    delta=at.astimezone(timezone.utc)-datetime(1970,1,1,tzinfo=timezone.utc)
    return ((delta.days*86400+delta.seconds)*1000000+delta.microseconds)*1000

def ns_value(value):
    need(type(value) is str and re.fullmatch(r"[1-9][0-9]{0,19}",value),"ns_type")
    return int(value)

def wait(reason):
    return {"state":"COST_SOURCE_WAIT","reason":reason,"applied":0,"reserve_allowed":False,"G2":"UNPROVEN"}

def _raw_pin(document,pin,ref,limit):
    need(type(document) is dict,"document_type")
    raw=Q.canonical(document)+b"\n"
    need(pin["ref"]==ref and type(pin["bytes"]) is int and 0<pin["bytes"]==len(raw)<=limit
         and type(pin["sha256"]) is str and HEX.fullmatch(pin["sha256"])
         and pin["sha256"]==Q.raw_hash(raw),"raw_pin")
    return raw

def _fixed_target(rule):
    need(type(rule) is dict and type(rule.get("target")) is dict,"rule_target_shape")
    target=rule["target"];expected=T.TARGET
    pairs={"item":int(expected["item"]),"raw_stage":expected["stage"],"timerange":expected["timerange"],
        "pair":expected["pair"],"engine":expected["engine"],"config_sha256":expected["config_sha256"],
        "strategy_sha256":expected["strategy_sha256"],"result_sha256":expected["result_sha256"],
        "result_bytes":expected["result_bytes"],"strategy_class":expected["strategy_class"],
        "history_protocol":expected["history_protocol"],"historical_version":expected["historical_version"],
        "configured_fee_per_leg":expected["fee"]}
    need(all(target.get(k)==v for k,v in pairs.items()) and type(target.get("item")) is int
         and type(target.get("result_bytes")) is int,"fixed_target")
    for name,key in (("candidate_sha256","candidate_hash"),("input_sha256","input_sha256"),("evaluation_sha256","evaluation_sha256")):
        need(name not in target or target[name]==expected[key],"fixed_target_extra")

def _member(item):
    # This is an input-only, pure validator. Do not catch I/O/state exceptions.
    try:Receiver.validate(item)
    except (ValueError,KeyError,TypeError,AttributeError) as exc:raise SourceError("cost_source_typed_reference") from exc
    r=item["reference"]
    return {"cost_sample_key":r["cost_sample_key"],"reference_id":r["reference_id"],"selection_sha256":r["selection_sha256"],
        "economic_sha256":r["economic_sha256"],"root_source_sha256":item["root_source"]["sha256"]}

def _parse(doc,wire,representation,identity,*,enforce_current_time):
    need(type(identity) is dict and set(identity)==MODERN_FIELDS
         and representation in ("HTTP_BODY_AS_RECEIVED",FS.GZIP_REP),"modern_actual_cache_required")
    need(type(doc) is dict and type(doc.get("schema_version")) is int and doc["schema_version"]==1
         and doc.get("projection_kind")=="hub_receipts_v1" and doc.get("producer_id")=="local-01-qfthin","status_scope")
    generated=Q.stamp(doc.get("generated_at"));status=doc.get("cost_quote_status_v2")
    if status is None:return None,wait("NO_COST_STATUS")
    need(type(status) is dict,"status_shape")
    closed=status.get("closed_windows")
    if closed is None or closed==[]:return None,wait("NO_COMPLETE_CLOSED_WINDOW")
    need(type(closed) is list and 0<len(closed)<=2 and status.get("failed") is False
         and status.get("closed_window_state")=="ROOT_SEALED_SOURCE_ONLY_NOT_AUTHORIZATION","closed_status")
    eligible=[]
    for value in closed:
        mapping(value,CLOSED_KEYS,"closed_shape")
        rule=mapping(value["rule"],{"document","ref","bytes","sha256","mtime_ns","ctime_ns","control"},"rule_shape")
        need(type(rule["document"]) is dict and type(rule["document"].get("target")) is dict,"rule_document")
        target=rule["document"]["target"]
        if target.get("item")==int(T.TARGET["item"]):eligible.append(value)
    if not eligible:return None,wait("FIXED_TARGET_SOURCE_ABSENT")
    need(len(eligible)==1,"AMBIGUOUS_FIXED_TARGET_WINDOWS")
    value=eligible[0];window=value["window"];w=Q._window(window)
    need(type(value["schema_version"]) is int and value["schema_version"]==1
         and value["kind"]=="PROTECTED_ROOT_CLOSED_COST_WINDOW_V1"
         and value["representation"]=="ROOT_PROTECTED_SEAL_VIA_EXISTING_AUTHENTICATED_STATUS"
         and value["coverage"]=="COMPLETE_RETAINED_WINDOW_REFERENCES_NOT_ALL_MARKET_QUOTES_OR_FILLS"
         and value["source_complete"] is True and value["application_readiness"]=="SOURCE_ONLY_NOT_AUTHORIZATION","closed_contract")
    need(window["policy_sha256"]!=OLD_POLICY and w["package_sha256"]!=OLD_PACKAGE,"old_window_not_reusable")
    rule=value["rule"];_fixed_target(rule["document"])
    need(rule["sha256"]!=OLD_RULE,"old_rule_not_reusable")
    rule_raw=_raw_pin(rule["document"],rule,"native:control/cost_decision_rule_v1.json",8192)
    control=mapping(rule["control"],{"document","ref","bytes","sha256","mtime_ns","ctime_ns"},"control_shape")
    cfg=mapping(control["document"],{"schema_version","enabled","window","units","decision_rule_sha256"},"control_document")
    _raw_pin(cfg,control,"native:control/cost_quote_v2_config.json",8192)
    need(type(cfg["schema_version"]) is int and cfg["schema_version"]==2 and cfg["enabled"] is True and cfg["units"] is None
         and cfg["window"]==window and cfg["decision_rule_sha256"]==rule["sha256"],"independent_control_rule_pin")
    rdoc=rule["document"];need(type(rdoc.get("source")) is dict,"rule_source_shape")
    need(all(rdoc["source"].get(k)==w[k] for k in ("window_id","run_id","package_sha256","strategy_class","pair","starts_at","ends_at"))
         and rdoc["source"].get("policy_sha256")==window["policy_sha256"],"rule_window")
    start=ns(Q.stamp(w["starts_at"]));frozen=ns(Q.stamp(w["frozen_at"]));declared=ns(Q.stamp(rdoc.get("declared_at")))
    need(frozen<=declared<start,"rule_declaration")
    physical=[ns_value(pin[k]) for pin in (rule,control) for k in ("mtime_ns","ctime_ns")]
    need(all(declared<=x<start for x in physical),"physical_pre_window")
    inv=mapping(value["inventory"],{"body","sha256"},"inventory_shape")
    body=mapping(inv["body"],{"schema_version","kind","window_policy_sha256","sealed_at","coverage","conflict_count","members"},"inventory_body")
    need(type(body["schema_version"]) is int and body["schema_version"]==1
         and body["kind"]=="ORIGINAL_WRITER_CLOSED_COST_REFERENCE_INVENTORY"
         and body["window_policy_sha256"]==window["policy_sha256"] and body["coverage"]=="COMPLETE_CLOSED_WINDOW_NOT_STATUS_SUBSET"
         and type(body["conflict_count"]) is int and body["conflict_count"]==0 and inv["sha256"]==S.digest(body),"inventory_identity_or_conflict")
    sealed=Q.stamp(body["sealed_at"])
    need(Q.stamp(w["ends_at"])+timedelta(seconds=20)<=sealed<=generated,"closed_time")
    if enforce_current_time:need(Q.stamp(w["ends_at"])+timedelta(seconds=20)<=Q.stamp(S.now()),"future_window")
    rows=doc.get("cost_quote_observations_v2")
    need(type(rows) is list and len(rows)<=32,"typed_full_rows")
    selected=[];members=[]
    for item in rows:
        member=_member(item)
        if item["window"]["policy_sha256"]==window["policy_sha256"]:
            need(item["window"]==window,"typed_window");selected.append(item);members.append(member)
    members.sort(key=lambda m:m["cost_sample_key"])
    need(type(body["members"]) is list and all(type(m) is dict and set(m)==MEMBER_KEYS for m in body["members"])
         and members==body["members"] and len({m["cost_sample_key"] for m in members})==len(members),"full_member_equality")
    need(len(selected)>=2,"no_minimum_complete_references")
    for item in selected:
        ref=item["reference"];ready=ref["readiness"]
        need(ready["closed_sample"] is True and ready["level"]=="PRICE_ONLY" and ready["price_comparable"] is True
             and ready["amount_comparable"] is False and ready["profile_use"]=="FROZEN_COMPLETION_BENCHMARK_RULES_ONLY","price_only_complete_orders")
        need(item["root_source"]["ref"]=="native:cost_quote_v2/"+window["policy_sha256"]+"/events/"+ref["cost_sample_key"][11:]+".json","conflict_path")
    need({x["reference"]["side"] for x in selected}=={"buy","sell"},"both_sides")
    seal=mapping(value["seal_source"],{"ref","bytes","sha256"},"seal_source")
    need(seal["ref"]=="native:cost_quote_v2/"+window["policy_sha256"]+"/seal.json"
         and type(seal["bytes"]) is int and 0<seal["bytes"]<=65536 and type(seal["sha256"]) is str and HEX.fullmatch(seal["sha256"]),"seal_pointer")
    binding={"contract":"PROTECTED_ROOT_CLOSED_COST_WINDOW_V1_CONTROL_PIN","window":window,
        "inventory_sha256":inv["sha256"],"members_sha256":S.digest(members),"rule_sha256":rule["sha256"],
        "control_sha256":control["sha256"],"physical_ns":[str(x) for x in physical],"seal_source":seal}
    source={"closed":deepcopy(value),"items":deepcopy(selected),"binding":binding,"binding_sha256":S.digest(binding),
        "generated_at":doc["generated_at"],"physical_commit_ns":max(physical)}
    capture={"schema_version":1,"kind":"ORIGINAL_MODERN_STATUS_GET_CAPTURE_NOT_NEW_AUTHORITY","representation":representation,
        "identity":deepcopy(identity),"wire_sha256":S.digest(wire),"wire_bytes":len(wire),"binding_sha256":source["binding_sha256"]}
    return source,capture

def read_current(root):
    try:doc,wire,representation,identity=FS.status_source(root)
    except ValueError as exc:raise SourceError("cost_source_cache_validation") from exc
    if representation not in ("HTTP_BODY_AS_RECEIVED",FS.GZIP_REP) or type(identity) is not dict or set(identity)!=MODERN_FIELDS:
        return None,wait("WAIT_EXISTING_MODERN_STATUS_ACQUISITION")
    try:source,capture=_parse(doc,wire,representation,identity,enforce_current_time=True)
    except (ValueError,KeyError,TypeError,AttributeError) as exc:
        if isinstance(exc,SourceError):raise
        raise SourceError("cost_source_contract_input") from exc
    if source is None:return None,capture
    capture["wire"]=wire
    return source,capture

def replay(wire,capture):
    """Integrity of an original-writer frozen capture; cannot authorize reserve."""
    mapping(capture,{"schema_version","kind","representation","identity","wire_sha256","wire_bytes","binding_sha256"},"capture_meta")
    need(type(capture["schema_version"]) is int and capture["schema_version"]==1
         and capture["kind"]=="ORIGINAL_MODERN_STATUS_GET_CAPTURE_NOT_NEW_AUTHORITY"
         and type(wire) is bytes and 0<len(wire)<=50000 and len(wire)==capture["wire_bytes"]
         and S.digest(wire)==capture["wire_sha256"],"capture_wire")
    identity=capture["identity"];mapping(identity,MODERN_FIELDS,"capture_identity")
    need(identity["http_wire_bytes"]==len(wire) and identity["http_wire_sha256"]==S.digest(wire),"capture_wire_identity")
    try:doc=FS.original_document(wire,{"representation":capture["representation"],**identity})
    except ValueError as exc:raise SourceError("cost_source_capture_decode") from exc
    if capture["representation"]=="HTTP_BODY_AS_RECEIVED":
        need(identity["http_content_encoding"]=="identity" and identity["logical_bytes"]==len(wire)
             and identity["logical_sha256"]==S.digest(wire),"capture_logical_identity")
    source,_=_parse(doc,wire,capture["representation"],identity,enforce_current_time=False)
    need(source is not None and source["binding_sha256"]==capture["binding_sha256"],"capture_source")
    return source
