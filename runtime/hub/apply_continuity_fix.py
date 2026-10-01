#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Apply the continuity fix: run refresh(write=True) so the engine persists the
corrected research_input_state (funding/mark ready=true) to the canonical state file.
Uses cached market (refresh_market=False) to avoid network; writes STATE_PATH + ROLE_PATH.
"""
import sys, json
sys.path.insert(0, "/opt/quant-fabric/10_scripts")
from v7_market_opportunity_engine import refresh

state = refresh(write=True, refresh_market=False)
inputs = state.get("research_input_state") or {}
print("=== research_input_state (after write) ===")
for name in ("bnb_funding_1h", "bnb_mark_1h", "bnb_ohlcv_1h", "cross_asset_ohlcv_1h"):
    row = inputs.get(name) or {}
    print(name, json.dumps({
        "ready": row.get("ready"),
        "covers_research_cutoff": row.get("covers_research_cutoff"),
        "last_timestamp_ms": row.get("last_timestamp_ms"),
    }, ensure_ascii=False))
print("\nWRITE_DONE timestamp=", state.get("timestamp"))
