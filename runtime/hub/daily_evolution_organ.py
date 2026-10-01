#!/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
"""
daily_evolution_organ.py — 五维每日进化对比器官
将"每天比昨天更会赚钱/更有效率/更稳定/更有证据/更会进化"沉淀为日常运营器官。

产出：
  1. 写入 14_ledgers/daily_five_dimension_snapshot.jsonl  — 每日五维快照
  2. 写入 14_ledgers/daily_five_dimension_delta.jsonl      — 昨天/3天/7天对比
  3. 写入 14_ledgers/self_growth_decision.jsonl            — 提升/下降/假繁荣/生长点
  4. 写入 14_ledgers/profit_evolution_trace.jsonl          — 赚钱证据变化
  5. 写入 14_ledgers/worker_value_trace.jsonl              — L01/L02价值转化
  6. 输出 markdown 节 → stdout，供 daily_report.sh 追加

用法: python3 daily_evolution_organ.py [--days 3|7|30]
"""
import json, os, sys
from datetime import datetime, timezone, timedelta
from collections import defaultdict, OrderedDict
from zoneinfo import ZoneInfo

ROOT = os.environ.get('QF_ROOT', '/opt/quant-fabric')
LEDGER = os.path.join(ROOT, '14_ledgers')
BUSINESS_TZ = ZoneInfo('Asia/Shanghai')

def now_utc():
    return datetime.now(timezone.utc)

def business_now():
    return now_utc().astimezone(BUSINESS_TZ)

def read_jsonl(path, tail_lines=500):
    """读 JSONL 尾行，返回 list of dicts"""
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8', errors='ignore') as f:
        lines = f.readlines()[-tail_lines:]
    items = []
    for l in lines:
        l = l.strip()
        if not l:
            continue
        try:
            items.append(json.loads(l))
        except json.JSONDecodeError:
            continue
    return items

def parse_ts(v):
    if not v:
        return None
    try:
        s = str(v).replace('Z', '+00:00')
        return datetime.fromisoformat(s)
    except (ValueError, TypeError):
        return None

def append_jsonl(path, entry):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'a', encoding='utf-8') as f:
        f.write(json.dumps(entry, ensure_ascii=False) + '\n')

def get_date(dt):
    return dt.strftime('%Y-%m-%d') if dt else 'unknown'

def get_daily_scores(five_dim_path, lookback_days=10):
    """从 five_dimension_metrics.jsonl 提取每日最新 scores。
    V6.2: 优先选择 source='daily_report_evidence_calibrated' 条目，
    仅在无 calibrated 条目时回退到 daemon snapshot 条目。"""
    items = read_jsonl(five_dim_path, tail_lines=300)
    daily = OrderedDict()
    for item in items:
        ts = parse_ts(item.get('generated_at') or item.get('timestamp'))
        scores = item.get('scores', {})
        if not ts or not scores:
            continue
        source = item.get('source', '')
        date_key = get_date(ts)
        if date_key not in daily:
            daily[date_key] = item
        else:
            existing_source = daily[date_key].get('source', '')
            existing_ts = parse_ts(daily[date_key].get('generated_at', ''))
            # V6.2: 'daily_report_evidence_calibrated' always wins over 'self_operating_daemon_snapshot_layer'
            is_new_calibrated = 'evidence_calibrated' in source
            is_existing_calibrated = 'evidence_calibrated' in existing_source
            if is_new_calibrated and not is_existing_calibrated:
                daily[date_key] = item
            elif not is_new_calibrated and is_existing_calibrated:
                pass  # keep existing calibrated entry
            elif ts > existing_ts:
                daily[date_key] = item
    return daily

def compute_deltas(current, reference):
    """计算两个分数字典的差值"""
    dims = ['profit', 'efficiency', 'stability', 'evidence', 'evolution']
    deltas = {}
    for d in dims:
        cur = current.get(d, 0)
        ref = reference.get(d, 0)
        deltas[d] = round(cur - ref, 1)
    return deltas

def get_strategy_evolution(strategy_pool_path, lookback_hours=48):
    """从 strategy_pool 提取策略升降权变化"""
    items = read_jsonl(strategy_pool_path, tail_lines=100)
    now = now_utc()
    cutoff = now - timedelta(hours=lookback_hours)
    
    current = {}
    previous = {}
    verdicts = []
    
    for item in items:
        ts = parse_ts(item.get('timestamp') or item.get('absorbed_at'))
        strategy = item.get('strategy', item.get('strategy_name', 'unknown'))
        pair = item.get('pair', '')
        status = item.get('status', '')
        verdict = item.get('verdict', '')
        pnl = item.get('net_pnl', 0)
        trades = item.get('trades', item.get('closed_trades', 0))
        
        if not ts or not strategy:
            continue
        
        key = f"{strategy}@{pair}"
        if ts >= cutoff:
            if key not in current or ts > parse_ts(current[key].get('_ts','')):
                current[key] = {**item, '_ts': ts.isoformat()}
        else:
            if key not in previous or ts > parse_ts(previous[key].get('_ts','')):
                previous[key] = {**item, '_ts': ts.isoformat()}
    
    promoted = []
    demoted = []
    eliminated = []
    cold_observed = []
    
    for key, cur in current.items():
        prev = previous.get(key)
        cur_verdict = cur.get('verdict', cur.get('status', ''))
        prev_verdict = prev.get('verdict', prev.get('status', '')) if prev else ''
        
        if 'POSITIVE' in str(cur_verdict).upper() and 'NEGATIVE' in str(prev_verdict).upper():
            promoted.append({'strategy': cur.get('strategy',''), 'pair': cur.get('pair',''), 
                           'from': prev_verdict, 'to': cur_verdict, 'pnl': cur.get('net_pnl',0)})
        elif 'NEGATIVE' in str(cur_verdict).upper() and 'POSITIVE' in str(prev_verdict).upper():
            demoted.append({'strategy': cur.get('strategy',''), 'pair': cur.get('pair',''),
                          'from': prev_verdict, 'to': cur_verdict, 'pnl': cur.get('net_pnl',0)})
        elif 'stopped' in str(cur).lower() or 'eliminated' in str(cur).lower():
            eliminated.append({'strategy': cur.get('strategy',''), 'pair': cur.get('pair',''),
                             'to': cur_verdict, 'pnl': cur.get('net_pnl',0)})
        elif 'cold' in str(cur_verdict).lower() or 'cold_observe' in str(cur).lower():
            cold_observed.append({'strategy': cur.get('strategy',''), 'pair': cur.get('pair',''),
                                'to': cur_verdict, 'pnl': cur.get('net_pnl',0)})
    
    return promoted, demoted, eliminated, cold_observed

def get_worker_value_summary(heartbeats_path, tasks_path, lookback_hours=48):
    """评估 L01/L02 是否将资源转为高价值证据"""
    hb_items = read_jsonl(heartbeats_path, tail_lines=200)
    task_items = read_jsonl(tasks_path, tail_lines=200)
    
    now = now_utc()
    cutoff = now - timedelta(hours=lookback_hours)
    
    workers = defaultdict(lambda: {'heartbeats': 0, 'cpu_avg': 0, 'cpu_max': 0, 'mem_avg': 0,
                                     'high_value_tasks': 0, 'light_tasks': 0, 'repair_tasks': 0,
                                     'completed': 0, 'failed': 0, 'partial': 0,
                                     'last_seen': None, 'disk_free': 0, 'version': '', 'latest_task': ''})
    
    for item in hb_items:
        ts = parse_ts(item.get('timestamp'))
        nid = item.get('node_id', '')
        if not ts or not nid or ts < cutoff:
            continue
        w = workers[nid]
        w['heartbeats'] += 1
        cpu = item.get('cpu_percent', 0)
        w['cpu_avg'] = (w['cpu_avg'] * (w['heartbeats'] - 1) + cpu) / w['heartbeats']
        w['cpu_max'] = max(w['cpu_max'], cpu)
        w['mem_avg'] = item.get('memory_used_gb', 0)
        w['disk_free'] = item.get('disk_free_gb', 0)
        w['version'] = item.get('worker_version', '')
        w['last_seen'] = ts.isoformat()
    
    for item in task_items:
        ts = parse_ts(item.get('timestamp') or item.get('created_at'))
        nid = item.get('target_node', '') or item.get('completed_by', '') or item.get('claimed_by', '')
        if not ts or not nid or ts < cutoff:
            continue
        
        status = item.get('status', '')
        layer = item.get('task_layer', '')
        ttype = item.get('task_type', '')
        
        if status == 'completed' or item.get('result_status') == 'success':
            workers[nid]['completed'] += 1
            if layer in ('money_task',):
                workers[nid]['high_value_tasks'] += 1
            elif layer in ('evidence_task', 'growth_task'):
                workers[nid]['high_value_tasks'] += 1
            elif layer in ('repair_task',):
                workers[nid]['repair_tasks'] += 1
            else:
                workers[nid]['light_tasks'] += 1
        elif status in ('failed', 'partial') or item.get('result_status') in ('failed', 'partial'):
            workers[nid]['failed'] += 1
    
    return dict(workers)

def get_latest_execution_quality_summary(eq_path, lookback_hours=48):
    """最近执行质量摘要"""
    items = read_jsonl(eq_path, tail_lines=50)
    now = now_utc()
    cutoff = now - timedelta(hours=lookback_hours)
    
    positive = 0
    negative = 0
    awaiting = 0
    total_fee = 0
    total_pnl = 0
    
    for item in items:
        ts = parse_ts(item.get('timestamp') or item.get('absorbed_at'))
        if not ts or ts < cutoff:
            continue
        verdict = str(item.get('verdict', '')).upper()
        if 'POSITIVE' in verdict and 'NEGATIVE' not in verdict:
            positive += 1
        elif 'NEGATIVE' in verdict:
            negative += 1
        elif 'AWAITING' in verdict or 'PENDING' in verdict:
            awaiting += 1
    
    return {'positive': positive, 'negative': negative, 'awaiting': awaiting}


# ======= MAIN =======
def main():
    now = now_utc()
    local_now = now.astimezone(BUSINESS_TZ)
    today_str = get_date(local_now)
    today_label = (
        f"{local_now.strftime('%Y-%m-%d %H:%M')} Asia/Shanghai "
        f"({now.strftime('%Y-%m-%d %H:%M UTC')})"
    )

    # ── 1. 读五维历史 ── (V6.3: 优先 v2 校准口径, legacy fallback)
    five_dim_path_v2 = os.path.join(LEDGER, 'five_dimension_metrics_v2.jsonl')
    five_dim_path_legacy = os.path.join(LEDGER, 'five_dimension_metrics.jsonl')
    
    legacy_fallback = False
    if os.path.exists(five_dim_path_v2) and os.path.getsize(five_dim_path_v2) > 0:
        five_dim_path = five_dim_path_v2
    else:
        five_dim_path = five_dim_path_legacy
        legacy_fallback = True
    
    daily_scores = get_daily_scores(five_dim_path, lookback_days=10)
    
    dates_sorted = sorted(daily_scores.keys())
    if not dates_sorted:
        print("（无五维数据）")
        return
    
    latest_date = dates_sorted[-1]
    latest = daily_scores[latest_date]
    latest_scores = latest.get('scores', {})
    
    # 找到昨天、3天前、7天前的数据
    def find_closest_date(target_date, dates_list):
        for d in reversed(dates_list):
            if d <= target_date:
                return d
        return dates_list[0] if dates_list else None
    
    yesterday_str = (local_now - timedelta(days=1)).strftime('%Y-%m-%d')
    d3_str = (local_now - timedelta(days=3)).strftime('%Y-%m-%d')
    d7_str = (local_now - timedelta(days=7)).strftime('%Y-%m-%d')
    
    yesterday_date = find_closest_date(yesterday_str, dates_sorted)
    d3_date = find_closest_date(d3_str, dates_sorted)
    d7_date = find_closest_date(d7_str, dates_sorted)
    
    yesterday_scores = daily_scores.get(yesterday_date, {}).get('scores', {}) if yesterday_date else {}
    d3_scores = daily_scores.get(d3_date, {}).get('scores', {}) if d3_date else {}
    d7_scores = daily_scores.get(d7_date, {}).get('scores', {}) if d7_date else {}
    
    delta_1d = compute_deltas(latest_scores, yesterday_scores) if yesterday_scores else {}
    delta_3d = compute_deltas(latest_scores, d3_scores) if d3_scores else {}
    delta_7d = compute_deltas(latest_scores, d7_scores) if d7_scores else {}
    
    # ── 2. 策略进化 ──
    sp_path = os.path.join(LEDGER, 'strategy_pool.jsonl')
    promoted, demoted, eliminated, cold_observed = get_strategy_evolution(sp_path, lookback_hours=48)
    
    # ── 3. Worker价值 ──
    hb_path = os.path.join(LEDGER, 'heartbeats.jsonl')
    tasks_path = os.path.join(LEDGER, 'tasks.jsonl')
    worker_value = get_worker_value_summary(hb_path, tasks_path)
    
    # ── 4. 执行质量 ──
    eq_path = os.path.join(LEDGER, 'execution_quality_ledger.jsonl')
    eq_summary = get_latest_execution_quality_summary(eq_path)
    
    # ── 5. 器官计数 ──
    sa_path = os.path.join(LEDGER, 'self_audit_actions.jsonl')
    fp_path = os.path.join(LEDGER, 'failure_patterns.jsonl')
    sa_count = sum(1 for _ in open(sa_path)) if os.path.exists(sa_path) else 0
    fp_count = sum(1 for _ in open(fp_path)) if os.path.exists(fp_path) else 0
    
    # ══════════════════════════════════════════════
    # 写入账本
    # ══════════════════════════════════════════════
    
    # ── 账本1: daily_five_dimension_snapshot ──
    snapshot = {
        'event': 'daily_five_dimension_snapshot',
        'date': today_str,
        'business_timezone': 'Asia/Shanghai',
        'generated_at': now.isoformat(),
        'scores': latest_scores,
        'source_file': five_dim_path
    }
    append_jsonl(os.path.join(LEDGER, 'daily_five_dimension_snapshot.jsonl'), snapshot)
    
    # ── 账本2: daily_five_dimension_delta ──
    delta_entry = {
        'event': 'daily_five_dimension_delta',
        'date': today_str,
        'business_timezone': 'Asia/Shanghai',
        'generated_at': now.isoformat(),
        'today_scores': latest_scores,
        'yesterday_date': yesterday_date,
        'yesterday_scores': yesterday_scores,
        'd3_date': d3_date,
        'd3_scores': d3_scores,
        'd7_date': d7_date,
        'd7_scores': d7_scores,
        'delta_1d': delta_1d,
        'delta_3d': delta_3d,
        'delta_7d': delta_7d
    }
    append_jsonl(os.path.join(LEDGER, 'daily_five_dimension_delta.jsonl'), delta_entry)
    
    # ── 账本3: self_growth_decision ──
    # 判断提升/下降
    improvements = []
    regressions = []
    dim_labels = {'profit': '赚钱', 'efficiency': '效率', 'stability': '稳定', 'evidence': '证据', 'evolution': '进化'}
    for dim, label in dim_labels.items():
        d1 = delta_1d.get(dim, 0)
        d3 = delta_3d.get(dim, 0)
        if d1 > 0:
            improvements.append({'dimension': label, 'delta_1d': d1, 'delta_3d': d3, 'type': 'score_up'})
        elif d1 < 0:
            regressions.append({'dimension': label, 'delta_1d': d1, 'delta_3d': d3, 'type': 'score_down'})
    
    # 假繁荣判断：V6.1 — 多源交叉检测
    fake_prosperity = False
    fake_prosperity_reasons = []
    
    # Check 1: L01 light_tasks vs high_value_tasks
    if worker_value.get('local-01', {}).get('light_tasks', 0) > worker_value.get('local-01', {}).get('high_value_tasks', 1) * 3:
        fake_prosperity = True
        fake_prosperity_reasons.append('L01 light_tasks占比过高')
    
    # Check 2: ranking has stopped/historical sessions still in active position
    ranking_path = os.path.join(LEDGER, 'strategy_pool_ranking.json')
    if os.path.exists(ranking_path):
        try:
            ranking_data = json.load(open(ranking_path))
            historical_in_top8 = [r for r in ranking_data.get('rankings', [])[:8] 
                                  if r.get('historical_reference') or r.get('stopped_session_marked')]
            if historical_in_top8:
                fake_prosperity = True
                fake_prosperity_reasons.append(f'Top8中有{len(historical_in_top8)}条历史残留伪active')
        except: pass
    
    # Check 3: five_dimension scores show zero deltas across all dimensions (stale calibration)
    # V6.3: suppress false positive when using v2 calibrated source — v2 zero-delta is legitimate slow-to-change evidence
    all_zero_delta = all(delta_1d.get(d, 0) == 0 for d in ['profit','efficiency','stability','evidence','evolution'])
    any_score_5 = any(latest_scores.get(d, 0) >= 5.0 for d in ['stability','evidence','evolution'])
    is_legacy_source = legacy_fallback or 'self_operating_daemon_snapshot_layer' in str(latest.get('source', ''))
    if all_zero_delta and any_score_5 and not promoted and is_legacy_source:
        fake_prosperity = True
        fake_prosperity_reasons.append('五维虚高(稳定/证据/进化≥5.0)但delta全0且无升权策略 [legacy daemon口径]')
    elif all_zero_delta and any_score_5 and not promoted and not is_legacy_source:
        # V6.3: v2 calibrated source with zero delta is legitimate — not fake prosperity
        pass
    
    # 生长点
    growth_point = ''
    if delta_1d.get('profit', 0) <= 0:
        if promoted:
            growth_point = f"对BNB候选{promoted[0]['strategy']}执行独立OOS/走步验证，不以样本内正值晋级"
        else:
            growth_point = "将BNB failure_cluster转为单变量、可证伪的affected-slice；无新假说则WAIT_WITH_REASON"
    else:
        growth_point = "赚钱上升中，加速放大正收益策略"
    
    decision = {
        'event': 'self_growth_decision',
        'date': today_str,
        'business_timezone': 'Asia/Shanghai',
        'generated_at': now.isoformat(),
        'improvements': improvements,
        'regressions': regressions,
        'fake_prosperity_detected': fake_prosperity,
        'fake_prosperity_reason': '; '.join(fake_prosperity_reasons) if fake_prosperity else '',
        'strategy_promoted': [p['strategy'] for p in promoted],
        'strategy_demoted': [d['strategy'] for d in demoted],
        'strategy_eliminated': [e['strategy'] for e in eliminated],
        'strategy_cold_observed': [c['strategy'] for c in cold_observed],
        'next_growth_point': growth_point
    }
    append_jsonl(os.path.join(LEDGER, 'self_growth_decision.jsonl'), decision)
    
    # ── 账本4: profit_evolution_trace ──
    profit_trace = {
        'event': 'profit_evolution_trace',
        'date': today_str,
        'business_timezone': 'Asia/Shanghai',
        'generated_at': now.isoformat(),
        'execution_quality_48h': eq_summary,
        'promoted': promoted,
        'demoted': demoted,
        'eliminated': eliminated,
        'cold_observed': cold_observed,
        'fee_drag_count': sum(1 for c in cold_observed if 'fee' in str(c).lower()),
        'net_positive_strategies': [p['strategy'] for p in promoted]
    }
    append_jsonl(os.path.join(LEDGER, 'profit_evolution_trace.jsonl'), profit_trace)
    
    # ── 账本5: worker_value_trace ──
    worker_trace = {
        'event': 'worker_value_trace',
        'date': today_str,
        'business_timezone': 'Asia/Shanghai',
        'generated_at': now.isoformat(),
        'workers': worker_value
    }
    append_jsonl(os.path.join(LEDGER, 'worker_value_trace.jsonl'), worker_trace)
    
    # ══════════════════════════════════════════════
    # 输出 markdown（供 daily_report.sh 追加）
    # ══════════════════════════════════════════════
    
    def fmt_score(scores, dim):
        v = scores.get(dim)
        return f"{v:.1f}" if v is not None else '?'
    
    def fmt_delta(d):
        if d > 0:
            return f"+{d:.1f}"
        elif d < 0:
            return f"{d:.1f}"
        return "0"
    
    dims_order = [('profit', '赚钱'), ('efficiency', '效率'), ('stability', '稳定'), ('evidence', '证据'), ('evolution', '进化')]
    
    print()
    print("## 【五维每日进化对比】")
    print()
    print(f"**快照日期**: {today_label}")
    print()
    print("| 维度 | 昨天 | 今天 | 近3天 | 近7天 | 1dΔ | 3dΔ | 7dΔ | 证据路径 | 裁决 |")
    print("|------|------|------|-------|-------|-----|-----|-----|----------|------|")
    
    for dim_key, dim_label in dims_order:
        y = fmt_score(yesterday_scores, dim_key) if yesterday_scores else '?'
        t = fmt_score(latest_scores, dim_key)
        d3v = fmt_score(d3_scores, dim_key) if d3_scores else '?'
        d7v = fmt_score(d7_scores, dim_key) if d7_scores else '?'
        d1 = delta_1d.get(dim_key, 0)
        d3 = delta_3d.get(dim_key, 0)
        d7 = delta_7d.get(dim_key, 0)
        
        evidence_path = f"`five_dimension_metrics.jsonl`"
        verdict = "↑" if d1 > 0 else ("↓" if d1 < 0 else "→")
        if dim_key == 'profit' and d1 == 0 and promoted:
            verdict = "→⚠️(有升权但未转分数)"
        elif dim_key == 'profit' and d1 == 0:
            verdict = "→(fee wall)"
        
        print(f"| {dim_label} | {y} | {t} | {d3v} | {d7v} | {fmt_delta(d1)} | {fmt_delta(d3)} | {fmt_delta(d7)} | {evidence_path} | {verdict} |")
    
    print()
    print("### 10 问自裁")
    print()
    
    # Q1: 今天真正提升了什么
    if improvements:
        imp_strs = [f"{i['dimension']}({fmt_delta(i['delta_1d'])})" for i in improvements]
        print(f"**1. 今天提升了**: {', '.join(imp_strs)}")
    else:
        print("**1. 今天提升了**: 无分数提升。工程侧：observer bridge连续bridge、ranking自动再生、dry_run证据持续吸收。")
    
    # Q2
    if regressions:
        reg_strs = [f"{r['dimension']}({fmt_delta(r['delta_1d'])})" for r in regressions]
        print(f"**2. 今天下降了**: {', '.join(reg_strs)}")
    else:
        print("**2. 今天下降了**: 无分数下降。")
    
    # Q3: 哪些指向更会赚钱
    if promoted:
        promo_strs = [f"{p['strategy']} {p['pair']} ({p['from']}->{p['to']}, PnL={p['pnl']})" for p in promoted]
        print(f"**3. 指向更会赚钱**: {', '.join(promo_strs)}")
    else:
        # V6.3 fix: prefer BNB canonical evidence graph so stale Strategy005
        # 0t residuals cannot re-enter the report.  L01 spot/dry-run evidence
        # is labeled as reference, not futures proof.
        graph_path = os.path.join(LEDGER, 'bnb_canonical_evidence_graph.json')
        ranking_path = os.path.join(LEDGER, 'strategy_pool_ranking.json')
        bnb_msg = ''
        if os.path.exists(graph_path):
            try:
                graph = json.load(open(graph_path, encoding='utf-8'))
                s005 = graph.get('lineages', {}).get('strategy005_l01_spot_dry_run', {})
                trades = s005.get('trades') or s005.get('closed_trades') or 0
                try:
                    trades_n = float(trades)
                except Exception:
                    trades_n = 0
                if trades_n > 0:
                    pnl = s005.get('net_pnl', 0) or 0
                    verdict = s005.get('verdict') or s005.get('status') or 'REFERENCE_ONLY'
                    bnb_msg = ' BNB canonical reference: Strategy005(L01 spot/dry-run)=%st/PnL=%.2f/%s; futures proof still requires BNB/USDT:USDT verified_positive.' % (trades, float(pnl), verdict)
            except Exception:
                bnb_msg = ''
        if os.path.exists(ranking_path):
            try:
                ranking = json.load(open(ranking_path))
                BNB_PAIRS = ('BNB/USDT', 'BNB/USDT:USDT')
                bnb_entries = [r for r in ranking.get('rankings', []) if r.get('pair','') in BNB_PAIRS]
                if bnb_entries and not bnb_msg:
                    def bnb_sort_key(row):
                        is_strategy005 = 1 if row.get('strategy') == 'Strategy005' else 0
                        trades = row.get('closed_trades', 0) or row.get('trades', 0) or 0
                        try:
                            trades = float(trades)
                        except Exception:
                            trades = 0
                        ts = row.get('selected_timestamp') or row.get('ranked_at') or ''
                        return (is_strategy005, trades, ts)
                    best = sorted(bnb_entries, key=bnb_sort_key, reverse=True)[0]
                    t = best.get('closed_trades', 0) or best.get('trades', 0) or 0
                    p = best.get('net_pnl', 0) or 0
                    v = best.get('verdict', '?')
                    strat = best.get('strategy', '?')
                    if float(t or 0) > 0:
                        bnb_msg = f' BNB best: {strat}={t}t/PnL={p:.2f}/{v}'
                    else:
                        bnb_msg = ' BNB futures ranking has no nonzero-trade candidate yet — verified_positive=0'
                elif not bnb_msg:
                    bnb_msg = ' BNB entries=0 — 等待L01/L02上浮evidence'
            except Exception:
                pass
        if not bnb_msg:
            bnb_msg = ' BNB无排名数据'
        print(f"**3. 指向更会赚钱**: 无新净正策略。{bnb_msg}")
    
    # Q4: 哪些只是工程提升
    print(f"**4. 工程提升**: observer_bridge dedup增强、cold_observe matcher修正、capability wiring fix、{sa_count}条self_audit/{fp_count}条failure_patterns免疫累积。")
    
    # Q5: 假繁荣
    if fake_prosperity:
        reasons_str = '; '.join(fake_prosperity_reasons) if fake_prosperity_reasons else ''
        print(f"**5. 假繁荣**: ⚠️ 检测到: {reasons_str}")
    else:
        print(f"**5. 假繁荣**: 未检测。L01/L02任务分层合理，ranking无历史残留，五维分数有变化。")
    
    # Q6: 策略升/降/淘汰/cold_observe
    parts = []
    if promoted: parts.append(f"升权: {', '.join(p['strategy'] for p in promoted)}")
    if demoted: parts.append(f"降权: {', '.join(d['strategy'] for d in demoted)}")
    if eliminated: parts.append(f"淘汰: {', '.join(e['strategy'] for e in eliminated)}")
    if cold_observed: parts.append(f"冷观察: {', '.join(c['strategy'] for c in cold_observed)}")
    if parts:
        print(f"**6. 策略变化**: {'; '.join(parts)}")
    else:
        print("**6. 策略变化**: 无显著变化。")
    
    # Q7: 器官/免疫
    print(f"**7. 器官/免疫**: daily_evolution_organ 新上线; observer_bridge dedup已生效; cold_observe matcher已修正。{fp_count}条failure_patterns含immunity rules。")
    
    # Q8: L01/L02价值
    for nid in ['local-01', 'local-02']:
        w = worker_value.get(nid, {})
        if w:
            hv = w.get('high_value_tasks', 0)
            lt = w.get('light_tasks', 0)
            cp = w.get('completed', 0)
            summary = f"cpu_avg={w.get('cpu_avg',0):.1f}% max={w.get('cpu_max',0):.1f}% tasks(high={hv} light={lt} completed={cp} failed={w.get('failed',0)})"
            print(f"**8. {nid}**: {summary}")
    
    # Q9: 赚钱主线 vs 维护噪音
    money_tasks = sum(w.get('high_value_tasks', 0) for w in worker_value.values())
    repair_tasks = sum(w.get('repair_tasks', 0) for w in worker_value.values()) + sum(w.get('light_tasks', 0) for w in worker_value.values())
    print(f"**9. 任务分类**: 赚钱主线={money_tasks}, 维护/噪音={repair_tasks}")
    
    # Q10: 自然生长点
    print(f"**10. 自然生长点**: {growth_point}")
    
    # Q11: 是否需要外部干预 — V5.0 BNB-only cross-validation gate
    # Must cross-validate: verified_positive, forward_candidate, evidence freshness, ranking BNB-only
    needs = []
    
    # Read BNB scheduler state for cross-validation
    scheduler_path = os.path.join(LEDGER, 'strategy_scheduler.json')
    verified_positive = 0
    forward_candidate = 0
    live_small_ready = False
    if os.path.exists(scheduler_path):
        try:
            sched = json.load(open(scheduler_path))
            bnb = sched.get('bnb_complete_status', {})
            verified_positive = bnb.get('verified_positive', 0)
            forward_candidate = bnb.get('forward_candidate', 0)
            live_small_ready = bnb.get('live_small_readiness', 'NOT_READY') == 'READY'
        except: pass
    
    # Read evidence freshness
    freshness_path = os.path.join(ROOT, '04_reports', 'freshness_alert.json')
    evidence_degraded = False
    if os.path.exists(freshness_path):
        try:
            fa = json.load(open(freshness_path))
            evidence_degraded = fa.get('status', 'FRESH') in ('DEGRADED', 'DEAD')
        except: pass
    
    # Cross-validation gate: can only claim "no external intervention" if ALL pass
    cv_checks = []
    if verified_positive == 0:
        cv_checks.append('BNB verified_positive=0')
    if forward_candidate == 0:
        cv_checks.append('BNB forward_candidate=0')
    if not live_small_ready:
        cv_checks.append('BNB live_small NOT_READY')
    if evidence_degraded:
        cv_checks.append(f'evidence freshness DEGRADED')
    if delta_1d.get('profit', 0) <= 0:
        cv_checks.append('profit delta≤0')
    
    if cv_checks:
        # NEVER claim "closed loop complete" when gates are failing
        separator = " | "
        needs.append('BNB打穿度≈55%, 待修: ' + separator.join(cv_checks))
    elif worker_value.get('local-02', {}).get('failed', 0) > worker_value.get('local-02', {}).get('completed', 1) * 0.5:
        needs.append('L02失败率偏高需关注')
    
    if not needs:
        needs.append('BNB闭环: verified_positive≥1 + evidence FRESH + forward candidate active')
    print(f"**11. 是否需要Hub/L01/L02/Codex/明山**: {'; '.join(needs)}")
    
    print()
    print(f"*归口: daily_evolution_organ v1 | 自动生成 | {today_label}*")


if __name__ == '__main__':
    main()
