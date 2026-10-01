#!/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11
"""live_small_readiness_probe — auto-collect readiness metrics without starting live_small.
Reads: strategy_pool_ranking, live_canary_ledger, execution_quality, results, latest_node_state.
Writes: live_small_readiness_ledger.jsonl — cumulative readiness evidence.
No LLM needed. Every 4h.
"""
import json, os
from datetime import datetime, timezone

now = datetime.now(timezone.utc)
ts = now.isoformat()

LEDGERS = '/opt/quant-fabric/14_ledgers'
RANKING = f'{LEDGERS}/strategy_pool_ranking.json'
CANARY = f'{LEDGERS}/live_canary_ledger.jsonl'
EQ = f'{LEDGERS}/execution_quality_ledger.jsonl'
RESULTS = f'{LEDGERS}/results.jsonl'
STATE = f'{LEDGERS}/latest_node_state.json'
OUT = f'{LEDGERS}/live_small_readiness_ledger.jsonl'

def read_jsonl(path, limit=50):
    lines = []
    try:
        with open(path, 'r') as f:
            for line in f:
                line = line.strip()
                if line:
                    try: lines.append(json.loads(line))
                    except: pass
    except: pass
    return lines[-limit:]

def read_json(path):
    try:
        with open(path, 'r') as f:
            return json.load(f)
    except:
        return {}

def safe_number(value, default=0):
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default

# Collect readiness metrics
report = {
    "event": "live_small_readiness_probe",
    "timestamp": ts,
    "generated_by": "live_small_readiness_organ",
    "readiness": {}
}

# 1. Active DB
state = read_json(STATE)
workers = state.get('workers', {})
for node_id, w in workers.items():
    report['readiness'][f'{node_id}_active'] = w.get('heartbeat_ok', False)
    report['readiness'][f'{node_id}_version'] = w.get('worker_version', '')

# 2. Strategy pool: closed trades, PnL
ranking = read_json(RANKING)
rankings = [
    r for r in ranking.get('rankings', [])
    if r.get('pair') == 'BNB/USDT:USDT'
    and not r.get('historical_reference')
    and not r.get('stopped_session_marked')
]
closed_trades_total = sum(int(safe_number(r.get('closed_trades'))) for r in rankings)
positive_trades = sum(1 for r in rankings if safe_number(r.get('net_pnl')) > 0)
negative_trades = sum(1 for r in rankings if safe_number(r.get('net_pnl')) < 0)
report['readiness']['total_closed_trades'] = closed_trades_total
report['readiness']['strategies_with_positive_pnl'] = positive_trades
report['readiness']['strategies_with_negative_pnl'] = negative_trades

# 3. Live canary
canary_lines = read_jsonl(CANARY, 10)
canary_trades = 0
canary_first_trade = False
for c in canary_lines:
    ct = c.get('total_trades', c.get('closed_trades', 0))
    if ct and ct > 0:
        canary_trades = ct
        canary_first_trade = True
        break
report['readiness']['live_canary_first_trade'] = canary_first_trade
report['readiness']['live_canary_total_trades'] = canary_trades

# 4. Execution quality
eq_lines = read_jsonl(EQ, 20)
eq_checks = len(eq_lines)
report['readiness']['execution_quality_checks'] = eq_checks

# 5. FreqAI first closed
factory = read_json(f'{LEDGERS}/bnb_factory_state.json')
verified_positive = int(safe_number(factory.get('verified_positive')))
forward_candidate = int(safe_number(factory.get('forward_candidate')))
report['readiness']['verified_positive'] = verified_positive
report['readiness']['forward_candidate'] = forward_candidate
report['readiness']['freqai_first_closed'] = False

# 6. Authorization scope
from glob import glob
auth_files = glob(f'{LEDGERS}/../09_configs/authorization_scope*.json')
report['readiness']['authorization_scope_exists'] = len(auth_files) > 0

# 7. Readiness gate
gates = [
    report['readiness'].get('local-01_active'),
    report['readiness'].get('local-02_active'),
    verified_positive > 0,
    forward_candidate > 0,
    positive_trades > 0,
    closed_trades_total >= 20,
]
gates_passed = sum(1 for g in gates if g)
report['readiness']['gates_passed'] = gates_passed
report['readiness']['gates_total'] = len(gates)
report['readiness']['ready'] = gates_passed >= len(gates)  # all gates

report['verdict'] = 'NOT_READY' if not report['readiness']['ready'] else 'CANDIDATE_READY_REVIEW_BY_MINGSHAN'

# Write to ledger
try:
    with open(OUT, 'a') as f:
        f.write(json.dumps(report) + '\n')
except Exception as e:
    print(f"ERROR: {e}")
