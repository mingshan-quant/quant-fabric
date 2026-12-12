"""Opt-in reception of the separate v2 appendix; never calls v1/job code.

First typed source and frozen choice are immutable. Later observations replace
only a small witness projection. Conflicts retain both sources, never apply or
count another economic sample. Missing/corrupt/full costs do not stop research.
"""
from copy import deepcopy
from datetime import timedelta
from decimal import Context, localcontext
from pathlib import Path
import json
import re
import stat
import feedback_state as FS
import supply_core as S
import cost_quote_window_v2 as Q

SOURCES = "state/cost_quote_v2_sources"
RECORDS = "state/cost_quote_v2_records"
CONFLICTS = "state/cost_quote_v2_conflicts"
MAX_EVENTS,MAX_RECORDS,MAX_CONFLICTS = 32,32,32
MAX_SOURCE,MAX_RECORD,MAX_TOTAL = 8192,4096,4*1024*1024
KEYS = ("cost_quote_observations_v2","cost_quote_status_v2")
REP = "STATUS_TYPED_COST_REFERENCE_V2_NOT_HTTP_OR_ROOT_RAW"
HEX = re.compile(r"[0-9a-f]{64}\Z")
REFERENCE_KEYS = set("schema_version contract_revision kind window_id policy_sha256 run_id package_sha256 strategy_class trade_id pair order_id cost_sample_key economic_sha256 side order_type filled_at filled_quantity average_fill_price fill_basis native_fill_event_count native_order reference_price reference_basis raw_sha256 exchange_at selection_sha256 age_microseconds signed_adverse_deviation_bps price_notional_quote signed_adverse_deviation_quote units readiness diagnostic sources qualification reference_id evidence".split())

def need(ok,reason):
    if not ok: raise ValueError("cost_quote_receive_"+reason)

def encoded(value):
    return S.canonical(value)+b"\n"

def _read(path,limit):
    need(not path.is_symlink() and path.is_file(),"file_boundary")
    st=path.stat()
    need(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and 0<st.st_size<=limit,"file_boundary")
    raw=path.read_bytes()
    def pairs(items):
        out={}
        for k,v in items: need(k not in out,"duplicate_key");out[k]=v
        return out
    def bad(_): raise ValueError("cost_quote_receive_number")
    doc=json.loads(raw,object_pairs_hook=pairs,parse_float=bad,parse_constant=bad)
    need(len(raw)==st.st_size and encoded(doc)==raw,"file_changed")
    after=path.stat()
    need((st.st_ino,st.st_size,st.st_mtime_ns)==(after.st_ino,after.st_size,after.st_mtime_ns),"file_changed")
    return doc,raw

def _folder(root,name):
    p=root/name
    need(not p.is_symlink() and not p.parent.is_symlink(),"path_boundary")
    if p.exists(): need(p.is_dir(),"path_boundary")
    return p

def _files(folder,limit):
    if not folder.exists(): return []
    rows=sorted(folder.iterdir())
    need(len(rows)<=limit and all(p.suffix==".json" and HEX.fullmatch(p.stem) for p in rows),"partition_bound")
    return rows

def _identity(doc,wire,representation,identity):
    need(representation in ("HTTP_BODY_AS_RECEIVED",FS.GZIP_REP),"actual_cache_required")
    need(doc.get("schema_version")==1 and doc.get("projection_kind")=="hub_receipts_v1"
         and doc.get("producer_id")=="local-01-qfthin","status_scope")
    Q.stamp(doc.get("generated_at"))
    return {"path":"/api/research/status","as_of":doc["generated_at"],"wire_sha256":S.digest(wire),"wire_bytes":len(wire),
        "logical_sha256":identity.get("logical_sha256",S.digest(wire)),
        "logical_bytes":identity.get("logical_bytes",len(wire)),
        "representation":representation,"http_content_encoding":identity.get("http_content_encoding","identity")}

def _check_get(value):
    need(type(value) is dict and set(value)=={"path","as_of","wire_sha256","wire_bytes","logical_sha256","logical_bytes","representation","http_content_encoding"}
         and value["path"]=="/api/research/status","source_get")
    Q.stamp(value["as_of"])
    need(all(type(value[k]) is str and HEX.fullmatch(value[k]) for k in ("wire_sha256","logical_sha256"))
         and type(value["wire_bytes"]) is int and 0<value["wire_bytes"]<=50000
         and type(value["logical_bytes"]) is int and 0<value["logical_bytes"]<=262144,"source_get")
    if value["http_content_encoding"]=="gzip":
        need(value["representation"]==FS.GZIP_REP and value["logical_bytes"]<=value["wire_bytes"]*64,"source_get")
    else:
        need(value["http_content_encoding"]=="identity" and value["representation"]=="HTTP_BODY_AS_RECEIVED"
             and value["wire_bytes"]==value["logical_bytes"] and value["wire_sha256"]==value["logical_sha256"],"source_get")

def _price_only(item):
    """Check a Root-attested typed subset; D does NOT read the Root raw file.

    Authenticity still comes from the existing verified HTTPS status cache.
    A checksum/typed summary alone is never independent source authentication.
    """
    import cost_quote_units_v2 as U
    ref=item["reference"];w=Q._window(item["window"]);e=ref["evidence"]
    need(type(ref["schema_version"]) is int and ref["schema_version"]==2
         and type(ref["contract_revision"]) is int and ref["contract_revision"]==2,
         "price_only_reference_schema")
    need(U.validate_summary(e.get("unit_evidence"),w,item["window"])==ref["units"],"unit_evidence")
    native=dict(ref["native_order"])
    native.update(order_id=ref["order_id"],ft_trade_id=ref["trade_id"],ft_pair=ref["pair"],
        ft_order_side=ref["side"],order_type=ref["order_type"],
        order_filled_date=ref["filled_at"])
    trade={"id":ref["trade_id"],"pair":ref["pair"],"strategy":ref["strategy_class"],
           "is_open":e["trade_is_open"]}
    c=Q._context(item["window"],native,trade,ref["units"])
    selection=item["selection"]["body"];chosen=selection["selected_quote"]
    need(set(selection)=={"schema_version","contract_revision","kind","cost_sample_key",
             "economic_sha256","selection_rule","selected_quote"}
         and type(selection["schema_version"]) is int and selection["schema_version"]==2
         and type(selection["contract_revision"]) is int and selection["contract_revision"]==2
         and selection["kind"]=="FROZEN_ASOF_SELECTION_V2"
         and selection["selection_rule"]=="LATEST_ELIGIBLE_EXCHANGE_TIME_THEN_RAW_SHA256"
         and type(chosen) is dict and set(chosen)=={"raw_sha256","raw_bytes","exchange_at","bid","ask"}
         and type(chosen["raw_bytes"]) is int and 0<chosen["raw_bytes"]<=Q.MAX_RAW
         and type(chosen["raw_sha256"]) is str and HEX.fullmatch(chosen["raw_sha256"])
         and Q.number(chosen["bid"],positive=True)<=Q.number(chosen["ask"],positive=True),
         "price_only_selection")
    need(ref["economic_sha256"]==c["economic_sha256"]
         and ref["native_order"]==c["native_order"]
         and ref["filled_quantity"]==Q.text(c["filled"])
         and ref["average_fill_price"]==Q.text(c["average"])
         and ref["raw_sha256"]==chosen["raw_sha256"]
         and ref["exchange_at"]==chosen["exchange_at"],"price_only_native")
    reference=Q.number(chosen["ask"] if ref["side"]=="buy" else chosen["bid"],positive=True)
    with localcontext(Context(prec=80)):
        deviation=Q.text((c["average"]-reference)*(1 if ref["side"]=="buy" else -1)/reference*10000)
    ready=c["closed_sample_ready"]
    need(ref["reference_price"]==Q.text(reference)
         and ref["fill_basis"]=="NATIVE_AGGREGATE_AVERAGE_AT_ORDER_FILLED_DATE_NOT_PER_FILL_EXECUTIONS"
         and ref["native_fill_event_count"]=="UNKNOWN"
         and ref["reference_basis"]=="ASOF_ASK_BUY_BID_SELL_NOT_EXACT_FILL_QUOTE"
         and ref["signed_adverse_deviation_bps"]==(deviation if ready else "UNKNOWN")
         and ref["price_notional_quote"]==ref["signed_adverse_deviation_quote"]=="UNKNOWN"
         and ref["readiness"]=={"closed_sample":ready,"reason":c["readiness_reason"],
             "price_comparable":True,"amount_comparable":False,"per_fill_causality_proven":False,
             "profile_use":"FROZEN_COMPLETION_BENCHMARK_RULES_ONLY" if ready else "NOT_ELIGIBLE",
             "level":"PRICE_ONLY" if ready else "DIAGNOSTIC_ONLY"}
         and ref["diagnostic"]=={"signed_benchmark_deviation_bps":deviation,"usable_for_profile":False}
         and ref["qualification"]=="DRYRUN_ASOF_BENCHMARK_NOT_LIVE_SLIPPAGE"
         and ref["sources"]=={"fill":"SIMULATED_NATIVE_SQLITE_AVERAGE",
             "reference":"INDEPENDENT_PUBLIC_MARKET_OBSERVATION",
             "fees":"NOT_INCLUDED_CONFIGURATION_RATE_IS_SEPARATE","live_execution":"NOT_OBSERVED"},
         "price_only_derived")

def validate(item):
    need(type(item) is dict and set(item)=={"schema_version","kind","representation","window","reference","selection","root_source"}
         and type(item["schema_version"]) is int and item["schema_version"]==2
         and item["kind"]=="PROTECTED_ROOT_COST_REFERENCE_V2"
         and item["representation"]=="TYPED_COMPACT_NOT_ROOT_RAW_OR_HTTP_BODY","event_shape")
    w=Q._window(item["window"]);ref=item["reference"]
    need(type(ref) is dict and set(ref)==REFERENCE_KEYS,"reference_shape")
    Q.classify_reference(None,ref)
    need(all(ref[k]==w[k] for k in ("window_id","run_id","package_sha256","strategy_class","pair"))
         and ref["policy_sha256"]==item["window"]["policy_sha256"]
         and ref["pair"] in Q.PAIRS and type(ref["trade_id"]) is int
         and 0<ref["trade_id"]<=2**53-1
         and type(ref["order_id"]) is str and Q.ORDER.fullmatch(ref["order_id"])
         and ref["side"] in ("buy","sell") and ref["order_type"] in ("market","limit"),"identity")
    selection=item["selection"]
    need(type(selection) is dict and set(selection)=={"body","selection_sha256","inventory_sha256","candidate_count"}
         and selection["selection_sha256"]==ref["selection_sha256"]
         and S.digest(selection["body"])==ref["selection_sha256"]
         and selection["body"]["cost_sample_key"]==ref["cost_sample_key"]
         and selection["body"]["economic_sha256"]==ref["economic_sha256"]
         and type(selection["candidate_count"]) is int and 0<selection["candidate_count"]<=Q.MAX_SAMPLES
         and type(selection["inventory_sha256"]) is str and HEX.fullmatch(selection["inventory_sha256"]),"selection")
    e=ref["evidence"]
    evidence_keys={"native_snapshot_sha256","snapshot_at","sample_sha256","trade_is_open","request_started_at","received_at","selection_inventory"}
    need(type(e) is dict and set(e) in (evidence_keys,evidence_keys|{"unit_evidence"}),"evidence")
    inv=e["selection_inventory"]
    need(type(inv) is dict and set(inv)=={"inventory_sha256","candidate_count","retained_form"}
         and inv["inventory_sha256"]==selection["inventory_sha256"]
         and inv["candidate_count"]==selection["candidate_count"]
         and inv["retained_form"]=="FULL_INVENTORY_IN_IMMUTABLE_ROOT_SOURCE","inventory")
    start,received,exchange,fill,snapshot=map(Q.stamp,(e["request_started_at"],e["received_at"],ref["exchange_at"],ref["filled_at"],e["snapshot_at"]))
    need(Q.stamp(w["starts_at"])<=start<=received< Q.stamp(w["ends_at"])
         and received<=fill<=snapshot and Q.stamp(w["starts_at"])<=fill<Q.stamp(w["ends_at"])
         and 0<=(received-start).total_seconds()<=w["max_http_elapsed_ms"]/1000
         and 0<=(fill-exchange).total_seconds()<=w["max_pre_fill_age_ms"]/1000
         and type(ref["age_microseconds"]) is int
         and ref["age_microseconds"]==(fill-exchange)//timedelta(microseconds=1),"time")
    if "unit_evidence" in e:
        _price_only(item)
    else:
        # Legacy unknown-unit sources remain valid and cannot self-promote.
        need(ref["units"]=={"amount_unit":"UNKNOWN","price_unit":"UNKNOWN","quote_currency":"UNKNOWN"}
             and all(ref[k]=="UNKNOWN" for k in ("signed_adverse_deviation_bps","price_notional_quote","signed_adverse_deviation_quote"))
             and ref["readiness"]["profile_use"]=="NOT_ELIGIBLE"
             and ref["readiness"]["closed_sample"] is False,"unknown_units")
    source=item["root_source"]
    need(type(source) is dict and set(source)=={"ref","sha256","bytes","representation"}
         and source["representation"]=="IMMUTABLE_ROOT_FULL_SELECTION_AND_REFERENCE_V2"
         and type(source["bytes"]) is int and 0<source["bytes"]<=50000
         and type(source["sha256"]) is str and HEX.fullmatch(source["sha256"]),"root_source")
    key=ref["cost_sample_key"].removeprefix("cost-order-")
    rid=ref["reference_id"].removeprefix("cost-ref-")
    prefix="native:cost_quote_v2/"+ref["policy_sha256"]+"/"
    need(source["ref"] in (prefix+"events/"+key+".json",prefix+"conflicts/"+rid+".json"),"root_source_ref")
    need(len(encoded(item))<=7000,"event_bound")
    return key

def _native_key(ref):
    return S.digest({k:ref[k] for k in ("run_id","package_sha256","strategy_class","trade_id","pair","order_id")})

def _source(source):
    need(type(source) is dict and set(source)=={"schema_version","representation","event","status_get"}
         and source["schema_version"]==2 and source["representation"]==REP,"source_shape")
    key=validate(source["event"])
    _check_get(source["status_get"])
    need(Q.stamp(source["status_get"]["as_of"])>=Q.stamp(source["event"]["reference"]["evidence"]["snapshot_at"]),"source_get_future_event")
    return key

def _record(source,raw):
    item=source["event"];ref=item["reference"];key=validate(item)
    _check_get(source["status_get"])
    need(Q.stamp(source["status_get"]["as_of"])>=Q.stamp(ref["evidence"]["snapshot_at"]),"source_get_future_event")
    return {"schema_version":2,"kind":"COST_QUOTE_RECEPTION_V2","cost_sample_key":ref["cost_sample_key"],
        "first_reference_id":ref["reference_id"],"selection_sha256":ref["selection_sha256"],
        "first_source":{"path":SOURCES+"/"+key+".json","sha256":S.digest(raw),"bytes":len(raw),"representation":REP},
        "latest_status_source":source["status_get"],
        "latest_witness_sha256":S.digest(ref["evidence"]),
        "disposition":"WAIT_V2_SOURCE_SCOPE_UNITS_AND_FROZEN_POLICY_NOT_APPLIED"}

def _consume_locked(root,doc,get,report):
    sd,rd,cd=(_folder(root,p) for p in (SOURCES,RECORDS,CONFLICTS))
    _check_get(get)
    sources={}
    for p in _files(sd,MAX_RECORDS):
        src,raw=_read(p,MAX_SOURCE)
        need(_source(src)==p.stem,"source_shape")
        sources[p.stem]=(src,raw)
    native_owners={}
    for key,(src,raw) in sources.items():
        native=_native_key(src["event"]["reference"])
        need(native not in native_owners,"duplicate_native_order")
        native_owners[native]=key
    records={}
    for p in _files(rd,MAX_RECORDS):
        rec,raw=_read(p,MAX_RECORD);need(p.stem in sources,"orphan_record")
        original=_record(*sources[p.stem])
        need(type(rec) is dict and set(rec)==set(original) and
             all(rec[k]==original[k] for k in rec if k not in ("latest_status_source","latest_witness_sha256")),"record_binding")
        _check_get(rec["latest_status_source"])
        need(type(rec["latest_witness_sha256"]) is str and HEX.fullmatch(rec["latest_witness_sha256"]),"record_witness")
        need(Q.stamp(rec["latest_status_source"]["as_of"])>=Q.stamp(original["latest_status_source"]["as_of"]),"record_witness_time")
        records[p.stem]=(rec,raw)
    conflicts={}
    for p in _files(cd,MAX_CONFLICTS):
        src,raw=_read(p,MAX_SOURCE);key=_source(src)
        need(_native_key(src["event"]["reference"]) in native_owners
             and src["event"]["reference"]["reference_id"]=="cost-ref-"+p.stem,"conflict_binding")
        conflicts[p.stem]=(src,raw)
    need(len(sources)*(MAX_SOURCE+MAX_RECORD)+len(conflicts)*MAX_SOURCE<=MAX_TOTAL,"total_reserved_bound")
    # First-source-before-record recovery: no re-GET, cursor, reservation or job.
    for key,(src,raw) in sources.items():
        if key not in records:
            rec=_record(src,raw);S.atomic_bytes(rd/(key+".json"),encoded(rec),maximum=MAX_RECORD)
            records[key]=(rec,encoded(rec));report["recovered"]+=1
    rows=doc.get(KEYS[0],[])
    need(type(rows) is list and len(rows)<=MAX_EVENTS,"event_list_bound")
    for item in rows:
        try:
            key=validate(item);ref=item["reference"];report["seen"]+=1
            src={"schema_version":2,"representation":REP,"event":deepcopy(item),"status_get":deepcopy(get)}
            raw=encoded(src);need(len(raw)<=MAX_SOURCE,"source_bound")
            native=_native_key(ref)
            owner=native_owners.get(native)
            if owner is not None:
                classified=(Q.classify_reference(sources[owner][0]["event"]["reference"],ref)
                    if owner==key else {"state":"WINDOW_POLICY_CONFLICT_SAME_NATIVE_ORDER"})
                if classified["state"]!="SAME_ECONOMIC_SAMPLE":
                    rid=ref["reference_id"].removeprefix("cost-ref-")
                    if rid not in conflicts:
                        need(len(conflicts)<MAX_CONFLICTS,"conflict_capacity")
                        S.exclusive(cd/(rid+".json"),raw);conflicts[rid]=(src,raw)
                    report["conflicts"]+=1;continue
                rec=deepcopy(records[key][0])
                if Q.stamp(get["as_of"])>=Q.stamp(rec["latest_status_source"]["as_of"]):
                    rec["latest_status_source"]=deepcopy(get);rec["latest_witness_sha256"]=S.digest(ref["evidence"])
                    S.atomic_bytes(rd/(key+".json"),encoded(rec),maximum=MAX_RECORD)
                    records[key]=(rec,encoded(rec))
                report["duplicates"]+=1;continue
            need(len(sources)<MAX_RECORDS and (len(sources)+1)*(MAX_SOURCE+MAX_RECORD)+len(conflicts)*MAX_SOURCE<=MAX_TOTAL,"capacity_wait")
            rec=_record(src,raw);need(len(encoded(rec))<=MAX_RECORD,"record_bound")
            S.exclusive(sd/(key+".json"),raw)
            S.atomic_bytes(rd/(key+".json"),encoded(rec),maximum=MAX_RECORD)
            sources[key],records[key]=(src,raw),(rec,encoded(rec));native_owners[native]=key;report["received"]+=1
        except (OSError,ValueError,TypeError,KeyError,UnicodeError):
            report["failed"]+=1
    report.update(state=("V2_PARTIAL_RECEIVED_WAIT" if sources else "V2_COST_BRANCH_WAIT") if report["failed"]
        else "V2_RECEIVED_NOT_APPLIED" if sources else "OPTIONAL_NOT_PRESENT",
        records=len(sources),reserved_bytes=len(sources)*(MAX_SOURCE+MAX_RECORD)+len(conflicts)*MAX_SOURCE)
    return report

def consume(root):
    report={"state":"V2_COST_BRANCH_WAIT","seen":0,"received":0,"duplicates":0,"conflicts":0,
        "failed":0,"recovered":0,"applied":0,"blocks_original_research":False}
    try:
        root=Path(root)
        need(root.is_dir() and not root.is_symlink() and not (root/"state").is_symlink(),"root_boundary")
        root=root.resolve()
        doc,wire,rep,identity=FS.status_source(root)
        if KEYS[0] not in doc and not _folder(root,SOURCES).exists(): return {**report,"state":"OPTIONAL_NOT_PRESENT"}
        lock=root/"state/cost_quote_v2.lock"
        need(not lock.is_symlink() and (not lock.exists() or lock.is_file() and lock.stat().st_nlink==1),"lock_boundary")
        with S.lock(lock,wait=False):
            doc,wire,rep,identity=FS.status_source(root)
            return _consume_locked(root,doc,_identity(doc,wire,rep,identity),report)
    except (OSError,ValueError,TypeError,KeyError,UnicodeError,RecursionError):
        return {**report,"reason":"cost_quote_receive_source_or_capacity"}

