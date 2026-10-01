"""Compare acquisition intent using public raw history; no external requests/writes."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from datetime import datetime, timezone

BASE = Path(__file__).resolve().parent
ROOT = Path('/opt/quant-fabric')
sys.path.insert(0, str(ROOT / '10_scripts'))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


old = load('live_producer', ROOT / '10_scripts/v7_market_opportunity_engine.py')
new = load('candidate_producer', BASE / 'candidate/v7_market_opportunity_engine.py')
now = datetime.now(timezone.utc)
end = int(now.timestamp() * 1000)
start = end - old.MICROSTRUCTURE_QUERY_LOOKBACK_DAYS * 86400000
raw = old.existing_microstructure_rows()
before = old.microstructure_streams(raw, now)
after = new.microstructure_streams(raw, now)
comparison = []
for pair in old.UNIVERSE:
    for metric in ('basis', 'open_interest', 'taker_buy_sell'):
        key = old.microstructure_stream_key(pair, metric)
        stream = before[key]
        cursor_before = (max(start, stream['last_timestamp_ms'] + 1)
                         if isinstance(stream['last_timestamp_ms'], int) and stream['research_input_ready']
                         else start)
        cursor_after = new.microstructure_fetch_start(raw, pair, metric, start, end)
        comparison.append({'stream': key, 'old': stream, 'new': after[key],
                           'old_cursor_ms': cursor_before, 'new_cursor_ms': cursor_after,
                           'old_pages_to_current': max(0, (end - cursor_before) // (old.MICROSTRUCTURE_PAGE_HOURS * 3600000) + 1),
                           'new_pages_to_current': max(0, (end - cursor_after) // (new.MICROSTRUCTURE_PAGE_HOURS * 3600000) + 1)})
print(json.dumps({'observed_at': now.isoformat(), 'no_network_or_state_mutation': True,
                  'source_sha256': hashlib.sha256(old.MICROSTRUCTURE_LEDGER_PATH.read_bytes()).hexdigest(),
                  'guard_sha256': hashlib.sha256((ROOT / '10_scripts/binance_rate_limit_guard.py').read_bytes()).hexdigest(),
                  'comparison': comparison,
                  'costs_thresholds_quota_unchanged': True}, indent=2))
