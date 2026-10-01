#!/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
"""One-shot: create live_canary_ledger.jsonl if missing. Idempotent."""
import json, os
from datetime import datetime, timezone

ledger_path = '/opt/quant-fabric/14_ledgers/live_canary_ledger.jsonl'

if os.path.exists(ledger_path):
    print("OK: live_canary_ledger.jsonl already exists")
else:
    init = {
        "event": "ledger_created",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "ledger": "live_canary_ledger",
        "schema_version": "1.0",
        "schema": {
            "event": "live_canary_trade",
            "trade_id": "int",
            "pair": "str",
            "entry_time": "iso8601",
            "exit_time": "iso8601",
            "entry_price": "float",
            "exit_price": "float",
            "amount": "float",
            "stake_amount": "float",
            "profit_abs": "float",
            "profit_pct": "float",
            "fee_open": "float",
            "fee_close": "float",
            "exit_reason": "str",
            "duration_minutes": "float",
            "strategy": "str"
        },
        "created_by": "hub_create_live_canary_ledger_script",
        "note": "Pre-req for Level 4 live canary evidence tracking"
    }
    with open(ledger_path, 'w') as f:
        f.write(json.dumps(init) + '\n')
    print(f"CREATED: {ledger_path}")
