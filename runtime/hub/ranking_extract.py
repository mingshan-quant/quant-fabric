#!/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
"""Extract top 8 from strategy_pool_ranking.json for daily report."""
import json, os

path = '/opt/quant-fabric/14_ledgers/strategy_pool_ranking.json'
if not os.path.exists(path):
    # Try strategy_pool.jsonl fallback
    pool_path = '/opt/quant-fabric/14_ledgers/strategy_pool.jsonl'
    if os.path.exists(pool_path):
        entries = []
        with open(pool_path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entries.append(json.loads(line))
                except:
                    pass
        # Get latest per strategy
        latest = {}
        for e in entries:
            eid = e.get('strategy', e.get('strategy_name', ''))
            pair = e.get('pair', 'BTC/USDT')
            tf = e.get('timeframe', '1h')
            key = (eid, pair, tf)
            ts = e.get('timestamp', e.get('created_at', ''))
            if key not in latest or ts > latest[key].get('timestamp', ''):
                latest[key] = e
        # Sort by net_pnl descending
        ranked = sorted(latest.values(), key=lambda x: float(x.get('net_pnl', x.get('pnl_net', 0))), reverse=True)
        print('| Rank | Strategy | Pair | TF | Trades | Net PnL | WR | Status |')
        print('|------|----------|------|----|--------|---------|----|--------|')
        for i, e in enumerate(ranked[:8]):
            sid = e.get('strategy', e.get('strategy_name', '?'))
            pair = e.get('pair', '?')
            tf = e.get('timeframe', '?')
            trades = e.get('trades', e.get('total_trades', e.get('n_trades', '?')))
            pnl = e.get('net_pnl', e.get('pnl_net', e.get('close_profit_abs', 0)))
            wr = e.get('winrate', e.get('win_rate', '?'))
            st = e.get('status', e.get('stage', '?'))
            print(f'| {i+1} | {sid} | {pair} | {tf} | {trades} | {float(pnl):.2f} | {wr} | {st} |')
    else:
        print('（无排名数据）')
    exit(0)

with open(path) as f:
    data = json.load(f)

rankings = data if isinstance(data, list) else data.get('rankings', data.get('strategies', []))
print('| Rank | Strategy | Pair | TF | Trades | Net PnL | WR | Status |')
print('|------|----------|------|----|--------|---------|----|--------|')
for i, e in enumerate(rankings[:8]):
    sid = e.get('strategy', e.get('strategy_name', e.get('name', '?')))
    pair = e.get('pair', '?')
    tf = e.get('timeframe', '?')
    trades = e.get('trades', e.get('total_trades', e.get('n_trades', '?')))
    pnl = e.get('net_pnl', e.get('pnl_net', e.get('close_profit_abs', 0)))
    wr = e.get('winrate', e.get('win_rate', '?'))
    st = e.get('status', e.get('stage', '?'))
    print(f'| {i+1} | {sid} | {pair} | {tf} | {trades} | {float(pnl):.2f} | {wr} | {st} |')
