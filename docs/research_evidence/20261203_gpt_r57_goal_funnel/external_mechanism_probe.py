#!/usr/bin/env python3
"""Reproduce field/clock coverage only. No keys, accounts, orders or alpha claim."""
import json, math
from pathlib import Path
from datetime import datetime, timezone
p=Path(__file__).with_name("external_mechanism_data.json")
data=json.loads(p.read_text())
rows=sorted(data["open_interest"],key=lambda r:r["timestamp"])
assert len({r["timestamp"] for r in rows})==len(rows)
assert all(float(r["sumOpenInterest"])>0 for r in rows)
by_time={r["timestamp"]:r for r in rows}
samples=[]
for r in rows:
    prior=by_time.get(r["timestamp"]-24*3600*1000)
    # Earliest conservative research decision is one hour after OI period-end.
    decision=r["timestamp"]+3600*1000
    eligible=[f for f in data["funding"] if f["fundingTime"]<decision]
    if prior is not None and eligible:
        f=max(eligible,key=lambda f:f["fundingTime"])
        samples.append({"decision_ms":decision,"oi_end_ms":r["timestamp"],
                        "oi_log_change_24h":math.log(float(r["sumOpenInterest"])/float(prior["sumOpenInterest"])),
                        "settled_funding_time":f["fundingTime"],"settled_funding_rate":f["fundingRate"]})
        assert f["fundingTime"]<decision and r["timestamp"]<decision
out={"status":"FIELD_CLOCK_PROBE_PASS","economic_result":"NOT_TESTED","rows":len(rows),
     "first_utc":datetime.fromtimestamp(rows[0]["timestamp"]/1000,timezone.utc).isoformat(),
     "last_utc":datetime.fromtimestamp(rows[-1]["timestamp"]/1000,timezone.utc).isoformat(),
     "gaps":[[a["timestamp"],b["timestamp"]] for a,b in zip(rows,rows[1:]) if b["timestamp"]-a["timestamp"]!=3600*1000],
     "lagged_24h_samples":len(samples),"samples":samples,
     "pit_availability":"UNPROVEN: period-end plus 1h is a declared lag, not proof of historical publication time"}
Path(__file__).with_name("external_mechanism_probe_results.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n")
print(json.dumps({k:v for k,v in out.items() if k!="samples"},ensure_ascii=False,indent=2))

