#!/usr/bin/env python3
"""Read-only same-window inventory for declared 30/100 pools, without loading bars.

python pool_inventory_probe.py --manifest /path/to/pit_root/manifest.json \
  --pools-file /path/to/pools.json --start 2026-01-01T00:00:00Z \
  --end 2026-02-01T00:00:00Z --output pool_inventory.json

pools.json is the same JSON list of symbol lists accepted by
tools/run_research_block.py --pools-file. No universe is inferred from today's
exchangeInfo. Retired symbols remain present. Inventory is not PIT eligibility,
economic qualification, a backtest, or an ETA. No source files are modified.
"""
import argparse
from collections import Counter
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path

KINDS=("klines","markPriceKlines","fundingRate")


def clock(value):
    value=datetime.fromisoformat(value.replace("Z","+00:00"))
    if value.tzinfo is None or value.utcoffset()!=timedelta(0):
        raise ValueError("UTC_window_required")
    return int(value.timestamp()*1000)


def pin_bytes(tasks, role):
    pins={}
    for task in tasks:
        if role=="selected":
            pin=task.get("selected")
        else:
            pin=task.get("originals",{}).get(role)
        if isinstance(pin,dict) and pin.get("sha256") and isinstance(pin.get("bytes"),int):
            pins[pin["sha256"]]=pin["bytes"]
    return {"unique_objects":len(pins),"reported_bytes":sum(pins.values()),"pins":pins}


def probe(manifest,pools,start,end):
    if manifest.get("schema")!="QF_PIT_HISTORY_ACQUISITION_V1":
        raise ValueError("unsupported_manifest_schema")
    if start>=end:
        raise ValueError("empty_window")
    if not isinstance(pools,list) or not pools:
        raise ValueError("pools_must_be_nonempty_list")
    tasks=list(manifest["tasks"].values())
    inventory=manifest["symbols"]
    output=[]
    for n,pool in enumerate(pools):
        if not isinstance(pool,list) or not pool or len(set(pool))!=len(pool):
            raise ValueError("empty_or_duplicate_pool_members")
        selected=[]
        by_kind={}
        absent={}
        for kind in KINDS:
            # Match existing loader's funding edge coverage request.
            pad=2*86400000 if kind=="fundingRate" else 0
            matches=[t for t in tasks if t.get("symbol") in pool and t.get("kind")==kind
                     and t.get("start_ms",end)<end+pad and t.get("end_ms",start)>start-pad]
            selected.extend(matches)
            found={t["symbol"] for t in matches}
            absent[kind]=sorted(set(pool)-found)
            counts=Counter(t.get("state","UNKNOWN") for t in matches)
            by_kind[kind]={
                "overlapping_tasks_by_state":dict(sorted(counts.items())),
                "symbols_with_tasks":len(found),
                "symbols_without_overlapping_tasks":absent[kind],
                "reported_rows_in_selected_objects_not_window_clipped":
                    sum(t.get("coverage",{}).get("rows",0) for t in matches if t.get("state")=="ACQUIRED"),
                "tasks_reporting_gaps":
                    sum(bool(t.get("coverage",{}).get("gaps")) for t in matches),
                "pending_or_failed_task_identities":[
                    {"symbol":t["symbol"],"kind":kind,"start_ms":t.get("start_ms"),
                     "end_ms":t.get("end_ms"),"state":t.get("state","UNKNOWN")}
                    for t in matches if t.get("state") not in ("ACQUIRED","MISSING")]}
        sizes={role:pin_bytes(selected,role) for role in ("archive","checksum","selected")}
        output.append({"pool_index":n,"declared_symbols":len(pool),"symbols":pool,
            "pool_sha256":hashlib.sha256(json.dumps(sorted(pool),separators=(",",":")).encode()).hexdigest(),
            "not_in_archive_inventory":sorted(set(pool)-set(inventory)),
            "by_kind":by_kind,"known_object_sizes":sizes,
            "remaining_download_bytes":None,"remaining_download_eta_seconds":None,
            "PIT_eligibility":"NOT_INFERRED_FROM_ARCHIVE_PRESENCE"})
    return {"scope":"READ_ONLY_POOL_INPUT_INVENTORY_NO_RANKING_OR_LIVE_ACTION",
            "window_ms":[start,end],"collector_config":manifest.get("config"),
            "historical_eligibility_warning":"Retired symbols retained; historical known_at/effective_at eligibility is separate from current metadata.",
            "pools":output}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest",type=Path,required=True)
    p.add_argument("--pools-file",type=Path,required=True)
    p.add_argument("--start",required=True)
    p.add_argument("--end",required=True)
    p.add_argument("--output",type=Path)
    a=p.parse_args()
    manifest_raw=a.manifest.read_bytes()
    pool_raw=a.pools_file.read_bytes()
    result=probe(json.loads(manifest_raw),json.loads(pool_raw),clock(a.start),clock(a.end))
    result["manifest_sha256"]=hashlib.sha256(manifest_raw).hexdigest()
    result["pools_file_sha256"]=hashlib.sha256(pool_raw).hexdigest()
    result["script_sha256"]=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    raw=json.dumps(result,ensure_ascii=False,indent=2)+"\n"
    if a.output:
        a.output.write_text(raw)
    else:
        print(raw,end="")


if __name__=="__main__":
    main()

