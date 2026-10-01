#!/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
"""One-shot: create execution_quality_ledger.jsonl if missing. Idempotent."""
import json, os
from datetime import datetime, timezone

ledger_path = '/opt/quant-fabric/14_ledgers/execution_quality_ledger.jsonl'

if os.path.exists(ledger_path):
    print("OK: execution_quality_ledger.jsonl already exists")
else:
    init = {
        "event": "ledger_created",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "ledger": "execution_quality_ledger",
        "schema_version": "1.0",
        "schema": {
            "event": "execution_quality_verdict",
            "trade_id": "str",
            "strategy": "str",
            "pair": "str",
            "timeframe": "str",
            "verdict": "FEE_EROSION|SLIPPAGE_OK|EXIT_QUALITY_GOOD|ENTRY_TIMING_POOR|etc",
            "pnl_abs": "float",
            "fee_abs": "float",
            "fee_ratio": "float",
            "slippage_pct": "float",
            "source": "dry_run_db|backtest|l01_evidence",
            "evidence_ref": "str"
        },
        "created_by": "hub_create_execution_quality_ledger_script",
        "note": "Pre-req for Level 4 execution quality organ"
    }
    with open(ledger_path, 'w') as f:
        f.write(json.dumps(init) + '\n')
    print(f"CREATED: {ledger_path}")
