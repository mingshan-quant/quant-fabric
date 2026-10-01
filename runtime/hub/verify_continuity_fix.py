#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Verify the durable_futures_continuity_evidence fix: does the engine now read the
08-19 cloud-hub-01 continuity evidence (funding 08-19 / mark 08-15) and flip
funding/mark research_input_state to ready?

Dry-run only: refresh(write=False) does NOT write STATE_PATH.
"""
import sys, json
sys.path.insert(0, "/opt/quant-fabric/10_scripts")
from v7_market_opportunity_engine import durable_futures_continuity_evidence, refresh

proofs = durable_futures_continuity_evidence()
print("=== durable_futures_continuity_evidence (post-fix) ===")
out = {}
for pair, p in proofs.items():
    comps = p.get("components") or {}
    out[pair] = {
        "task_id": p.get("task_id"),
        "stored_as": p.get("stored_as"),
        "funding_last_ts": (comps.get("funding") or {}).get("last_timestamp_ms"),
        "mark_last_ts": (comps.get("mark") or {}).get("last_timestamp_ms"),
        "ohlcv_last_ts": (comps.get("ohlcv") or {}).get("last_timestamp_ms"),
    }
print(json.dumps(out, ensure_ascii=False, indent=2))

print("\n=== research_input_state (dry-run, write=False) ===")
state = refresh(write=False, refresh_market=False)
inputs = state.get("research_input_state") or {}
for name in ("bnb_funding_1h", "bnb_mark_1h", "bnb_ohlcv_1h"):
    row = inputs.get(name) or {}
    print(name, json.dumps({
        "ready": row.get("ready"),
        "covers_research_cutoff": row.get("covers_research_cutoff"),
        "last_timestamp_ms": row.get("last_timestamp_ms"),
        "source": row.get("source"),
    }, ensure_ascii=False))
