"""Read-only optional v2 appendix. Never replaces or trims old ROUND/v1 rows."""
from copy import deepcopy
import re
from executor import cost_quote_runtime_v2 as R
from producer import cost_quote_window_v2 as Q

KEYS = ("cost_quote_observations_v2", "cost_quote_status_v2")
MAX_COMPACT = 7000

def _compact(event, raw, policy, partition, filename):
    ref = deepcopy(event["reference"])
    original = ref["evidence"]["selection_inventory"]
    ref["evidence"]["selection_inventory"] = {
        "inventory_sha256": original["inventory_sha256"],
        "candidate_count": len(original["candidate_sample_sha256s"]),
        "retained_form": "FULL_INVENTORY_IN_IMMUTABLE_ROOT_SOURCE"}
    selection = event["selection"]
    return {"schema_version":2,"kind":"PROTECTED_ROOT_COST_REFERENCE_V2",
        "representation":"TYPED_COMPACT_NOT_ROOT_RAW_OR_HTTP_BODY",
        "window":event["window"],"reference":ref,
        "selection":{"body":selection["body"],"selection_sha256":selection["selection_sha256"],
            "inventory_sha256":selection["evidence"]["inventory_sha256"],
            "candidate_count":len(selection["evidence"]["candidate_sample_sha256s"])},
        "root_source":{"ref":"native:cost_quote_v2/"+policy+"/"+partition+"/"+filename,
            "sha256":Q.raw_hash(raw),"bytes":len(raw),
            "representation":"IMMUTABLE_ROOT_FULL_SELECTION_AND_REFERENCE_V2"}}

def collect(bucket, reader, run, observation, tables):
    """Called only after original reader verified owner/snapshot/reconciliation."""
    if bucket is None: return
    try:
        if getattr(reader,"consumer_db",None) is None: return
        base = reader.consumer_db.parent / run["package_sha256"]
        config_path = base/"control"/R.CONFIG
        if not config_path.exists() and not config_path.is_symlink(): return
        cfg = R.configuration(base,run,require_pairs=False)
        if cfg is None: return
        R.need(cfg[1] == reader.consumer_db.stat().st_uid,"projection_owner")
        R.need(cfg[2]["window"]["body"]["pair"] in {t.get("pair") for t in tables["trades"]},"projection_pair_source")
        bucket.setdefault("quote_v2_items",{})
        bucket["quote_v2_state"] = "WAIT_NO_CAUSAL_SAMPLE"
        store = R.Observer(base,run,projection=True)
        if not store.window_dir.exists(): return
        store.inventory()  # Strict bounded owner/type/total traversal, no writes.
        policy_raw = R.read_raw(store.window_dir/"policy.json",store.uid,R.MAX_CONFIG)
        R.need(policy_raw == cfg[3],"projection_policy")
        current = {(o.get("ft_trade_id"),str(o.get("order_id"))):o for o in tables["orders"]}
        files = [(part,path) for part in ("events","conflicts")
                 for path in sorted((store.window_dir/part).iterdir()) if not path.name.endswith(".tmp")]
        R.need(len(files) <= R.MAX_EVENTS,"projection_event_capacity")
        counts = 0
        for part,path in files:
                counts += 1
                event,raw = R.read_event(path,store.uid)
                R.need(type(event) is dict and set(event) == {"schema_version","kind","window","selection","reference","source_body_sha256"}
                    and event["schema_version"] == 2 and event["kind"] == "ROOT_COST_REFERENCE_SOURCE_V2"
                    and event["window"] == cfg[2]["window"],"projection_source")
                ref = event["reference"]
                Q.classify_reference(None,ref)
                wanted = ref["cost_sample_key"].removeprefix("cost-order-") if part == "events" else ref["reference_id"].removeprefix("cost-ref-")
                R.need(path.name == wanted+".json","projection_source_name")
                R.need(all(ref[k] == run[k] for k in ("run_id","package_sha256","strategy_class"))
                    and ref["pair"] == cfg[2]["window"]["body"]["pair"]
                    and (ref["trade_id"],ref["order_id"]) in current,"projection_identity")
                R.need(event["selection"]["selection_sha256"] == ref["selection_sha256"]
                    and Q.raw_hash(Q.canonical(event["selection"]["body"])) == ref["selection_sha256"]
                    and event["selection"]["body"]["cost_sample_key"] == ref["cost_sample_key"],
                    "projection_selection")
                compact = _compact(event,raw,store.policy,part,path.name)
                R.need(len(R.encoded(compact)) <= MAX_COMPACT,"projection_compact_bound")
                bucket["quote_v2_items"].setdefault(ref["reference_id"],compact)
        bucket["quote_v2_state"] = "SOURCE_ONLY_NOT_APPLIED" if counts else "WAIT_NO_CAUSAL_SAMPLE"
        # The original reader already verified this exact current native
        # snapshot. A complete Root seal is separate from every row's readiness.
        from executor.cost_window_seal_v1 import project
        closed = project(store,run,observation,tables)
        if closed is not None:
            bucket.setdefault("quote_v2_closed_windows",{})[store.policy] = closed
    except Exception:
        # Preserve old v1 bucket/results even when this source has a bad row.
        bucket["quote_v2_state"] = "WAIT_SOURCE_OR_CAPACITY"
        bucket["quote_v2_failed"] = True

def attach(doc,bucket,compressed,fits,previous=None):
    for key in KEYS: doc.pop(key,None)
    if bucket is None:
        optional = deepcopy(previous or {})
    elif "quote_v2_state" not in bucket:
        return "OPTIONAL_NOT_PRESENT"
    else:
        rows = list(bucket.get("quote_v2_items",{}).values())
        proven = [type(r) is dict and type(r.get("reference")) is dict
            and r["reference"].get("units") == {"amount_unit":"UNKNOWN",
            "price_unit":"QUOTE_PER_BASE","quote_currency":"USDT"}
            and "unit_evidence" in r["reference"].get("evidence",{}) for r in rows]
        optional = {KEYS[0]:rows,KEYS[1]:{
            "state":bucket["quote_v2_state"],"events":len(rows),
            "coverage":"FROZEN_WINDOW_REFERENCES_ONLY_COMPLETE_STREAM_UNKNOWN",
            "cost_application":"NOT_APPLIED","source_units":
                "PRICE_ONLY_PER_REFERENCE" if proven and all(proven) else
                "MIXED_SEE_PER_REFERENCE" if any(proven) else "UNKNOWN",
            "failed":bool(bucket.get("quote_v2_failed"))}}
    if not optional: return "OPTIONAL_NOT_PRESENT"
    closed = list(bucket.get("quote_v2_closed_windows",{}).values()) if bucket is not None else optional.get(KEYS[1],{}).pop("closed_windows",[])
    optional.get(KEYS[1],{}).pop("closed_window_state",None)
    candidate = {**doc,**optional}
    if len(optional.get(KEYS[0],[])) <= R.MAX_EVENTS and fits(candidate,compressed):
        doc.update(optional)
        if closed:
            augmented = deepcopy(optional)
            augmented[KEYS[1]]["closed_windows"] = closed
            augmented[KEYS[1]]["closed_window_state"] = "ROOT_SEALED_SOURCE_ONLY_NOT_AUTHORIZATION"
            if len(closed) <= R.MAX_WINDOWS and fits({**doc,**augmented},compressed):
                doc.update(augmented)
            else:
                # No subset of seal members and no lost old v2/v1 rows.
                wait = deepcopy(optional)
                wait[KEYS[1]]["closed_windows"] = []
                wait[KEYS[1]]["closed_window_state"] = "WAIT_CLOSED_WINDOW_RESPONSE_CAPACITY"
                if fits({**doc,**wait},compressed): doc.update(wait)
        return "V2_SOURCE_FITS"
    wait = {KEYS[0]:[],KEYS[1]:{"state":"WAIT_STATUS_RESPONSE_CAPACITY",
        "cost_application":"NOT_APPLIED","coverage":"NOT_DELIVERED_NO_TRUNCATION"}}
    if fits({**doc,**wait},compressed): doc.update(wait)
    return "V2_CAPACITY_WAIT"

