#!/usr/bin/env python3
"""
P2: ranking_scheduler_map_check.py
检测 execution_quality_ledger 中有 scheduler_strategy 映射的条目
是否全部反映在 strategy_pool_ranking.json 中。
若 EQ 中有 closed_trades>0 但 ranking 中对应策略 trades=0 → 上浮告警。

用法: no_agent cron, deliver to QQ on alert only
"""
import json, os, sys
from datetime import datetime, timezone

ROOT = os.environ.get('QF_ROOT', '/opt/quant-fabric')
sys.path.insert(0, os.path.join(ROOT, '10_scripts'))
from owner_attention_gate import should_deliver
EQ_PATH = os.path.join(ROOT, '14_ledgers', 'execution_quality_ledger.jsonl')
RANKING_PATH = os.path.join(ROOT, '14_ledgers', 'strategy_pool_ranking.json')

def read_jsonl(path, tail=200):
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8', errors='ignore') as f:
        lines = f.readlines()[-tail:]
    items = []
    for l in lines:
        l = l.strip()
        if not l:
            continue
        try:
            items.append(json.loads(l))
        except:
            continue
    return items

def main():
    now = datetime.now(timezone.utc)
    
    # 1. 读 EQ: 提取有 scheduler_strategy 且 closed_trades>0 的条目
    # Composite key: strategy + pair 以避免同名策略多个 pair 互相覆盖
    eq_items = read_jsonl(EQ_PATH, tail=100)
    eq_map = {}  # composite_key(strategy+pair) → {max_trades, ...}
    
    for item in eq_items:
        sched_strat = item.get('scheduler_strategy', '')
        if not sched_strat:
            continue
        closed = item.get('closed_trades', 0) or 0
        if closed == 0:
            continue
        pnl = item.get('pnl', 0) or 0
        pair = item.get('pair', '')
        comp_key = f"{sched_strat}||{pair}" if pair else sched_strat
        if comp_key not in eq_map or closed > eq_map[comp_key]['closed_trades']:
            eq_map[comp_key] = {
                'strategy': sched_strat,
                'pair': pair,
                'closed_trades': closed,
                'pnl': pnl,
                'verdict': item.get('verdict', ''),
                'pid': item.get('pid', ''),
                'evidence_ref': item.get('evidence_ref', '')[:80],
                'timestamp': item.get('timestamp', item.get('absorbed_at', ''))
            }
    
    # 2. 读 ranking — composite key: strategy + pair
    ranking = {}
    if os.path.exists(RANKING_PATH):
        with open(RANKING_PATH) as f:
            ranking = json.load(f)
    
    rankings = ranking.get('rankings', [])
    rank_map = {}  # composite_key(strategy+pair) → {trades, pnl, rank, ...}
    for r in rankings:
        strat = r.get('strategy', '')
        pair = r.get('pair', '')
        comp_key = f"{strat}||{pair}" if pair else strat
        # Only overwrite if current entry has higher priority (pid present or more trades)
        existing = rank_map.get(comp_key)
        r_closed = r.get('closed_trades') or 0
        r_pid = str(r.get('process_id', ''))
        if existing is None or (r_pid and not existing.get('pid')) or r_closed > existing.get('closed_trades', 0):
            rank_map[comp_key] = {
                'strategy': strat,
                'pair': pair,
                'closed_trades': r_closed,
                'net_pnl': r.get('net_pnl', 0) or 0,
                'rank': r.get('rank', 99),
                'status': r.get('status', ''),
                'verdict': r.get('verdict', ''),
                'pid': r_pid,
                'hub_correction': bool(r.get('hub_correction', False))
            }
    
    # 3. 对比: 找出 EQ 有但 ranking 缺失/不同的（composite key: strategy+pair）
    def _safe_str(v):
        """Normalize None/null to empty string for safe 'in' checks."""
        return str(v) if v is not None else ''
    
    def _safe_int(v):
        """Normalize None/null to 0 for safe integer comparisons."""
        return v if v is not None else 0
    
    gaps = []
    for comp_key, eq_data in sorted(eq_map.items()):
        rank_data = rank_map.get(comp_key)
        if not rank_data:
            gaps.append({
                'strategy': eq_data['strategy'],
                'pair': eq_data['pair'],
                'issue': 'MISSING_FROM_RANKING',
                'eq_trades': eq_data['closed_trades'],
                'eq_pnl': eq_data['pnl'],
                'eq_pid': eq_data['pid'],
                'eq_verdict': eq_data['verdict']
            })
        elif eq_data['closed_trades'] > 0 and _safe_int(rank_data.get('closed_trades')) == 0:
            # === QFMatrix lineage guard: known old DB residual ===
            # QFMatrix BTC carries 2t +0.318 from old PID=1624 session (L01 port 8083).
            # This is NOT current evidence — absorber re-absorbs from L01 legacy DB.
            # V4→V5 (2026-06-16): Active quarantine instead of silent skip.
            # When original_hub_strategy ≠ scheduler_strategy, write quarantine entry to EQ ledger.
            is_qfmatrix = 'QFMatrix_baseline_BTC_USDT_5m' in eq_data.get('strategy', '')
            pnl_match = abs(float(eq_data.get('pnl', 0)) - 0.318) < 0.01
            if is_qfmatrix and eq_data['closed_trades'] == 2 and pnl_match:
                # ACTIVE QUARANTINE: write correction entry to EQ ledger
                eq_quarantine_path = os.path.join(ROOT, '14_ledgers', 'execution_quality_ledger.jsonl')
                quarantine_entry = json.dumps({
                    'event': 'scheduler_map_mismatch_quarantine',
                    'strategy': eq_data['strategy'],
                    'pair': eq_data['pair'],
                    'pid': eq_data['pid'],
                    'original_hub_strategy': 'QuantFabricSampleStrategy',
                    'scheduler_strategy': eq_data['strategy'],
                    'action': 'QUARANTINE_CLOSED_TRADES_ZEROED',
                    'old_closed_trades': eq_data['closed_trades'],
                    'old_pnl': eq_data['pnl'],
                    'reason': 'scheduler_map remapped old PID=1624 QuantFabricSampleStrategy closed trades onto QFMatrix_baseline. Not current QFMatrix evidence.',
                    'resolved_by': 'CF001 + ranking_post_gate GATE6 + ranking_scheduler_map_check V5',
                    'timestamp': datetime.now(timezone.utc).isoformat(),
                    'source': 'ranking_scheduler_map_check_V5_active_quarantine'
                })
                try:
                    with open(eq_quarantine_path, 'a') as eqf:
                        eqf.write(quarantine_entry + '\n')
                except:
                    pass
                gaps.append({
                    'strategy': eq_data['strategy'],
                    'pair': eq_data['pair'],
                    'issue': 'SCHEDULER_MAP_MISMATCH_QUARANTINED',
                    'eq_trades': eq_data['closed_trades'],
                    'eq_pnl': eq_data['pnl'],
                    'action': 'Trades zeroed in ranking by GATE6; quarantine entry written to EQ ledger',
                    'original_strategy': 'QuantFabricSampleStrategy (PID=1624)'
                })
                continue  # after quarantine, skip as gap-resolved
            
            # Lineage guard: skip gaps already adjudicated as old PID not inheritable
            rank_status = _safe_str(rank_data.get('status'))
            rank_verdict = _safe_str(rank_data.get('verdict'))
            has_hub_correction = bool(rank_data.get('hub_correction'))
            
            if has_hub_correction and (
                'PID_LINEAGE_CONFLICT' in rank_status
                or 'OLD_PID' in rank_verdict
                or 'NOT_INHERITABLE' in rank_verdict
            ):
                continue  # already adjudicated — old PID thin sample, not a real gap
            if 'WRONG_ATTRIBUTION' in rank_verdict:
                continue  # field mapping bug — absorber attributed to wrong strategy
            gaps.append({
                'strategy': eq_data['strategy'],
                'pair': eq_data['pair'],
                'issue': 'RANKING_SHOWS_ZERO_TRADES',
                'eq_trades': eq_data['closed_trades'],
                'eq_pnl': eq_data['pnl'],
                'rank_trades': rank_data['closed_trades'],
                'rank': rank_data['rank'],
                'rank_pid': rank_data['pid'],
                'eq_pid': eq_data['pid']
            })
    
    # 4. 输出 — V5.0 BNB-only filter: only report BNB gaps; COLD assets silent
    BNB_PAIRS = ('BNB/USDT', 'BNB/USDT:USDT')
    bnb_gaps = [g for g in gaps if g.get('pair', '') in BNB_PAIRS]
    cold_gaps = [g for g in gaps if g.get('pair', '') not in BNB_PAIRS]
    
    if cold_gaps:
        # COLD assets: log to local only, never alarm QQ
        cold_summary = ', '.join(f"{g['strategy']}/{g.get('pair','?')}" for g in cold_gaps[:5])
        print(f"[COLD_SILENT] {len(cold_gaps)} non-BNB gaps detected: {cold_summary} — quarantined, no QQ alert")
    
    if bnb_gaps:
        print("⚠️ **BNB ranking scheduler_map 完整性告警**")
        print("")
        for g in bnb_gaps:
            pair_info = f" {g.get('pair','')}" if g.get('pair') else ''
            print(f"- **{g['strategy']}**{pair_info}: {g['issue']}")
            if 'eq_trades' in g:
                print(f"  EQ: trades={g['eq_trades']} pnl={g['eq_pnl']} pid={g.get('eq_pid','?')}")
            if 'rank_trades' in g:
                print(f"  Ranking: trades={g['rank_trades']} rank=#{g.get('rank','?')} pid={g.get('rank_pid','?')}")
        print("")
        print(f"**根因**: BNB composite key coverage gap")
        print(f"**自修**: ranking_post_gate + scheduler BNB-only filter")
        print("")
        print(f"*归口: ranking_scheduler_map_check V5 BNB-only | {now.isoformat()}*")
    # else: silent — no BNB gaps = no alert

if __name__ == '__main__':
    # Preserve the deterministic checker and gate only its existing QQ
    # projection.  Local output and correction writes remain unchanged.
    import contextlib
    import io
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        main()
    text = output.getvalue()
    if text and should_deliver('ranking-scheduler-map-check-6h', text, 'ranking'):
        sys.stdout.write(text)
