#!/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11
"""v9 BNB layered strategy table generator.

Outputs markdown for daily_report.sh Section 4 replacement.
Reads strategy_pool_ranking.json and strategy_scheduler.json.
Applies tiered filtering: ACTIVE/OBSERVE_NEGATIVE/VERIFIED_POSITIVE in main table,
R4 per-variant in subtable, COLD/HISTORICAL/NULL_TRADES in appendix.
"""
import json, os, sys
from datetime import datetime, timezone

ROOT = os.environ.get('QF_ROOT', '/opt/quant-fabric')
RANKING_PATH = os.path.join(ROOT, '14_ledgers/strategy_pool_ranking.json')
SCHEDULER_PATH = os.path.join(ROOT, '14_ledgers/strategy_scheduler.json')
HOT_PAIR = 'BNB/USDT:USDT'

def load_ranking_doc():
    if not os.path.exists(RANKING_PATH):
        return {}
    with open(RANKING_PATH) as f:
        return json.load(f)

def load_ranking():
    r = load_ranking_doc()
    return [e for e in r.get('rankings', []) if e.get('pair', '') == HOT_PAIR]

def load_scheduler():
    if not os.path.exists(SCHEDULER_PATH):
        return {}
    with open(SCHEDULER_PATH) as f:
        return json.load(f)

def classify(entry):
    """Return tier label for a ranking entry."""
    status = str(entry.get('status', '')).upper()
    is_stopped = entry.get('stopped_session_marked') or entry.get('historical_reference')
    pid = entry.get('process_id', '')
    pnl = entry.get('net_pnl', 0) or 0

    if is_stopped:
        return 'HISTORICAL'
    if 'NULL_TRADES_UNRELIABLE' in status or 'NULL_TRADES' in status:
        return 'NULL_TRADES_UNRELIABLE'
    if 'COLD_ARCHIVE' in status or 'COLD' in status:
        return 'COLD_ARCHIVE'
    if entry.get('source', '') in ('external_cross_pair_complete', 'external_cross_tf_complete'):
        return 'COLD_REFERENCE'
    if float(pnl) > 0:
        return 'VERIFIED_POSITIVE'
    if float(pnl) < 0 and pid:
        return 'OBSERVE_NEGATIVE'
    if pid:
        return 'ACTIVE'
    return 'COLD_REFERENCE'

def main():
    ranking_doc = load_ranking_doc()
    rankings = [e for e in ranking_doc.get('rankings', []) if e.get('pair', '') == HOT_PAIR]
    scheduler = load_scheduler()
    
    # V5.0: Read Level gate with Chinese full names from bnb_factory_state_v2 output
    level_gate_path = os.path.join(ROOT, '14_ledgers/level_gate_v2.json')
    level_gate = {}
    if os.path.exists(level_gate_path):
        with open(level_gate_path) as f:
            level_gate = json.load(f)

    # Classify
    tiers = {'ACTIVE': [], 'OBSERVE_NEGATIVE': [], 'VERIFIED_POSITIVE': [],
             'COLD_ARCHIVE': [], 'HISTORICAL': [], 'NULL_TRADES_UNRELIABLE': [],
             'COLD_REFERENCE': []}
    for e in rankings:
        tier = classify(e)
        tiers[tier].append(e)

    # === MAIN TABLE: ACTIVE + OBSERVE_NEGATIVE + VERIFIED_POSITIVE ===
    main = tiers['ACTIVE'] + tiers['OBSERVE_NEGATIVE'] + tiers['VERIFIED_POSITIVE']
    # deduplicate by (strategy, pair)
    seen = set()
    main_dedup = []
    for e in main:
        key = (e.get('strategy', ''), e.get('pair', ''))
        if key not in seen:
            seen.add(key)
            main_dedup.append(e)

    print('## BNB 策略族 (v9 分层)')
    print('')
    # V5.0: Level Gate full-name header
    current_level_cn = level_gate.get('current_level_full_name_cn', '')
    current_level_machine = level_gate.get('current_level', '')
    vp = level_gate.get('verified_positive', 0)
    fc = level_gate.get('forward_candidate', 0)
    ls = level_gate.get('live_small_readiness', 'NOT_READY')
    print(f'**Level**: `{current_level_machine}` ({current_level_cn})')
    print(f'**L1-L9 全称**:')
    for lv in level_gate.get('levels', []):
        cn = lv.get('level_full_name_cn', lv.get('level', ''))
        passed = '✓' if lv.get('passed') else '✗'
        comp = lv.get('completion', 0)
        print(f'  - {lv.get("level")} {cn} — completion: {comp} — {passed}')
    print(f'**硬门**: verified_positive={vp} | forward_candidate={fc} | live_small={ls}')
    print('')
    if main_dedup:
        print('| Tier | Strategy | Pair | TF | Trades | Net PnL | PID | Status |')
        print('|------|----------|------|----|--------|---------|-----|--------|')
        for e in main_dedup:
            tier = classify(e)
            s = e.get('strategy', '?')[:25]
            p = e.get('pair', '?')
            tf = e.get('timeframe', '?')
            tr = e.get('closed_trades') or e.get('trades', 0) or 0
            pnl = e.get('net_pnl', 0) or 0
            pid = str(e.get('process_id', ''))[:8]
            st = e.get('status', '?')[:35]
            print(f'| {tier} | {s} | {p} | {tf} | {tr} | {pnl:.2f} | {pid} | {st} |')
    else:
        print('_主表为空 — 等待 BNB evidence 上浮_')

    # Summary
    active_n = len(tiers['ACTIVE'])
    obs_n = len(tiers['OBSERVE_NEGATIVE'])
    vp_n = len(tiers['VERIFIED_POSITIVE'])
    print(f'\n**主表统计**: ACTIVE={active_n} | OBSERVE_NEGATIVE={obs_n} | VERIFIED_POSITIVE={vp_n}')
    print(f'**active={active_n}** (废弃旧口径 active=15)')

    # === R4 PER-VARIANT SUBTABLE ===
    bnb = scheduler.get('bnb_complete_status', {})
    verdicts = bnb.get('stoploss_variant_verdicts', {})
    if verdicts:
        print('\n### COLD Appendix: historical FreqAI R4 variants')
        print('| Variant | Verdict |')
        print('|---------|---------|')
        for variant, verdict in verdicts.items():
            print(f'| {variant} | {verdict} |')
        r4_eq = bnb.get('r4_absorbed_to_eq_count', '?')
        r4_staging = bnb.get('r4_staging_entries', '?')
        print(f'\n*R4: {r4_staging} staging → {r4_eq} absorbed to EQ (unique, dedup applied)*')
        print(f'*verified_positive=0 | forward_candidate=0 | live_small=NOT_READY*')

    # === EVIDENCE-INDEX PARAMETER MATRIX ===
    matrix = ranking_doc.get('bnb_parameter_matrix_absorption', {}) if isinstance(ranking_doc, dict) else {}
    state = bnb.get('parameter_matrix_state') or matrix.get('status')
    if state:
        print('\n### Evidence-index Parameter Matrix (BNB futures)')
        print('| Metric | Value |')
        print('|--------|-------|')
        rows = [
            ('state', state),
            ('seen_results', matrix.get('seen_results', bnb.get('parameter_matrix_seen_results', 0))),
            ('negative_results', matrix.get('negative_results', bnb.get('parameter_matrix_negative_results', 0))),
            ('verified_positive', matrix.get('verified_positive', bnb.get('verified_positive', 0))),
            ('forward_candidate', matrix.get('forward_candidate', bnb.get('forward_candidate', 0))),
            ('live_small_readiness', matrix.get('live_small_readiness', bnb.get('live_small_readiness', 'NOT_READY'))),
            ('absorbed_by', bnb.get('parameter_matrix_absorbed_by', matrix.get('source', 'unknown'))),
        ]
        for key, value in rows:
            print(f'| {key} | {value} |')
        dup = bnb.get('parameter_matrix_duplicate_summary', {})
        if dup:
            print('\n| Task | Duplicate class | Variants |')
            print('|------|-----------------|----------|')
            focus = [
                'observer-organ-parameter_matrix-bnb_usdt_usdt-20260623-034500',
                'observer-organ-parameter_sweep-bnb_usdt_usd-20260623-040021',
                'observer-organ-parameter_sweep-bnb_usdt_usd-20260623-103022',
            ]
            for task_id in focus:
                meta = dup.get(task_id)
                if not meta:
                    continue
                variants = ','.join(meta.get('variants', []))
                print(f'| {task_id[-6:]} | {meta.get("duplicate_class", "UNKNOWN")} | {variants} |')
        print('\n*BNB futures matrix remains evidence-only: verified_positive=0, forward_candidate=0, live_small=NOT_READY.*')

    # === COLD APPENDIX (collapsed) ===
    cold_total = len(tiers['COLD_ARCHIVE']) + len(tiers['HISTORICAL']) + len(tiers['NULL_TRADES_UNRELIABLE']) + len(tiers['COLD_REFERENCE'])
    if cold_total > 0:
        print(f'\n### COLD Appendix ({cold_total} entries — not in main display)')
        print(f'COLD_ARCHIVE={len(tiers["COLD_ARCHIVE"])} | HISTORICAL={len(tiers["HISTORICAL"])} | NULL_TRADES={len(tiers["NULL_TRADES_UNRELIABLE"])} | REFERENCE={len(tiers["COLD_REFERENCE"])}')

    return 0

if __name__ == '__main__':
    sys.exit(main())
